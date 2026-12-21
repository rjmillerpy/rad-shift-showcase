"""Two-step sign-in: a password, then a code from an authenticator app.

Anyone may turn it on; admins must (User.can_admin), so a stolen admin
password alone can't moderate, ban or change the site.

Codes are the standard ones (RFC 6238: HMAC-SHA1, 6 digits, 30 seconds), so
any authenticator app works. A code is accepted for one step either side of
now, for clocks that drift, and never twice: the last step used is kept.

The app's secret is kept encrypted with a key derived from JWT_SECRET, so a
copy of the database alone can't make codes. Changing JWT_SECRET means
everyone turns two-step sign-in on again.

Backup codes: ten, shown once, each good once, kept only as hashes. They're
long and random, so a plain hash can't be reversed (as with session secrets).

Signing in with two-step on: the password gets a short-lived pass, not a
session (POST /auth/login). The pass and a code get the session
(POST /auth/login/code). Five wrong codes for one account in 15 minutes and
codes are refused until the 15 minutes are up, wherever they come from.

Lost the phone and the backup codes: someone with database access clears
users.two_step_secret and users.two_step_on_at, and deletes the account's
rows in two_step_backup_codes.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
import urllib.parse
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy.orm import Session

from app.auth.models import TwoStepBackupCode, User
from app.auth.recovery import AccountError
from app.auth.sessions import end_all_sessions, hash_secret
from app.common.config import Config
from app.common.utils import get_user
from app.ratelimit.constants import Policy
from app.ratelimit.service import hit

ISSUER = "RadShift"
DIGITS = 6
STEP_SECONDS = 30
DRIFT_STEPS = 1
SECRET_BYTES = 20  # 160 bits, as RFC 4226 recommends
BACKUP_CODES = 10
BACKUP_CODE_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i
BACKUP_CODE_LENGTH = 10  # about 49 bits
PASS_SECONDS = 300
PASS_TYPE = "second-step"  # nosec B105 - a token type label, not a secret
CLAIM_KEY = "pwd"
GUESSES = Policy("two-step", limit=5, window_seconds=15 * 60, per_user=True)

WRONG_PASSWORD = "That password isn't right."  # nosec B105 - a message
WRONG_CODE = "That code isn't right. Check the time on your phone, or use a backup code."
PASS_EXPIRED = "That took too long. Please sign in again."  # nosec B105 - a message
TOO_MANY = "Too many wrong codes. Try again in 15 minutes."
ALREADY_ON = "Two-step sign-in is already on."
NOT_STARTED = "Start setting up two-step sign-in first."
NOT_ON = "Two-step sign-in is off."


# ── Codes (RFC 4226 and 6238) ─────────────────────────────────────────────


def hotp(key: bytes, counter: int, digits: int = DIGITS) -> str:
    # RFC 6238: authenticator apps use HMAC-SHA-1, which SHA-1 collisions don't weaken.
    mac = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()  # NOSONAR (S4790)
    offset = mac[-1] & 0x0F
    number = struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**digits).zfill(digits)


def step_at(now: float) -> int:
    return int(now) // STEP_SECONDS


def matching_step(key: bytes, code: str, now: float, after: int | None) -> int | None:
    """The step `code` belongs to, near `now` and later than `after`, or None."""
    code = "".join(code.split())
    if len(code) != DIGITS or not code.isdigit():
        return None
    current = step_at(now)
    for step in range(current - DRIFT_STEPS, current + DRIFT_STEPS + 1):
        if (after is None or step > after) and hmac.compare_digest(hotp(key, step), code):
            return step
    return None


def setup_link(username: str, key: bytes) -> str:
    """The otpauth:// link an authenticator app reads from the QR code."""
    label = urllib.parse.quote(f"{ISSUER}:{username}")
    query = urllib.parse.urlencode(
        {"secret": readable_key(key), "issuer": ISSUER, "digits": DIGITS, "period": STEP_SECONDS}
    )
    return f"otpauth://totp/{label}?{query}"


def readable_key(key: bytes) -> str:
    """The key as typed into an app by hand: base32, no padding."""
    return base64.b32encode(key).decode("ascii").rstrip("=")


# ── Keeping the key ───────────────────────────────────────────────────────


def _fernet() -> Fernet:
    derived = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None, info=b"radshift two-step secrets"
    ).derive(Config.JWT_SECRET_KEY.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(derived))


def _seal(key: bytes) -> str:
    return _fernet().encrypt(key).decode("ascii")


def _open(sealed: str) -> bytes | None:
    try:
        return _fernet().decrypt(sealed.encode("ascii"))
    except InvalidToken:
        return None


# ── Turning it on and off ─────────────────────────────────────────────────


def is_on(user: User) -> bool:
    return user.two_step_on_at is not None


def start(user: User, password: str, db: Session) -> str:
    """A new key, not yet in use: the setup link for it."""
    if not user.check_password(password):
        raise AccountError(WRONG_PASSWORD)
    if is_on(user):
        raise AccountError(ALREADY_ON)
    key = secrets.token_bytes(SECRET_BYTES)
    user.two_step_secret = _seal(key)
    user.two_step_last_step = None
    db.commit()
    return setup_link(str(user.username), key)


def confirm(user: User, code: str, keep_session: int | None, db: Session) -> list[str]:
    """The first code proves the app has the key: turn it on, sign out
    everywhere else, and return the backup codes."""
    if is_on(user):
        raise AccountError(ALREADY_ON)
    key = _open(user.two_step_secret) if user.two_step_secret else None
    if key is None:
        raise AccountError(NOT_STARTED)
    _guess(user, db)
    step = matching_step(key, code, time.time(), None)
    if step is None:
        raise AccountError(WRONG_CODE)
    user.two_step_on_at = int(time.time())
    user.two_step_last_step = step
    end_all_sessions(user, db, keep=keep_session)
    return _new_backup_codes(user, db)


def check(user: User, password: str, code: str, db: Session) -> None:
    """Password and a code (or backup code), before changing two-step sign-in."""
    if not user.check_password(password):
        raise AccountError(WRONG_PASSWORD)
    if not is_on(user):
        raise AccountError(NOT_ON)
    if not verify(user, code, db):
        raise AccountError(WRONG_CODE)


def turn_off(user: User, password: str, code: str, db: Session) -> None:
    check(user, password, code, db)
    user.two_step_secret = None
    user.two_step_on_at = None
    user.two_step_last_step = None
    db.query(TwoStepBackupCode).filter_by(user_id=user.id).delete()
    db.commit()


def replace_backup_codes(user: User, password: str, code: str, db: Session) -> list[str]:
    check(user, password, code, db)
    return _new_backup_codes(user, db)


def backup_codes_left(user: User, db: Session) -> int:
    return db.query(TwoStepBackupCode).filter_by(user_id=user.id, used_at=None).count()


def _new_backup_codes(user: User, db: Session) -> list[str]:
    db.query(TwoStepBackupCode).filter_by(user_id=user.id).delete()
    codes = [
        "".join(secrets.choice(BACKUP_CODE_LETTERS) for _ in range(BACKUP_CODE_LENGTH))
        for _ in range(BACKUP_CODES)
    ]
    db.add_all(TwoStepBackupCode(user_id=user.id, code_hash=hash_secret(c)) for c in codes)
    db.commit()
    return [f"{c[:5]}-{c[5:]}" for c in codes]


# ── Checking a code ───────────────────────────────────────────────────────


def _guess(user: User, db: Session) -> None:
    """Count a try at a code. Always counted: guessing 6 digits must be slow."""
    if not hit(db, GUESSES, f"user:{user.username}", int(time.time())).allowed:
        raise AccountError(TOO_MANY)


def verify(user: User, code: str, db: Session) -> bool:
    """True for a fresh app code or an unused backup code, which is then used up."""
    key = _open(user.two_step_secret) if user.two_step_secret else None
    if key is None or not is_on(user):
        return False
    _guess(user, db)
    step = matching_step(key, code, time.time(), user.two_step_last_step)
    if step is not None:
        user.two_step_last_step = step
        db.commit()
        return True
    typed = "".join(ch for ch in code.lower() if ch.isalnum())
    if len(typed) != BACKUP_CODE_LENGTH:
        return False
    used = (
        db.query(TwoStepBackupCode)
        .filter_by(user_id=user.id, code_hash=hash_secret(typed), used_at=None)
        .update({TwoStepBackupCode.used_at: int(time.time())})
    )
    db.commit()
    return bool(used)


# ── The pass between the password and the code ───────────────────────────


def _password_mark(user: User) -> str:
    """Changes when the password does, so a pass dies with the old password."""
    return hashlib.sha256(str(user.password_hash).encode("utf-8")).hexdigest()[:16]


def issue_pass(user: User) -> str:
    now = datetime.now(UTC)
    claims: dict[str, Any] = {
        "sub": str(user.username),
        "type": PASS_TYPE,
        CLAIM_KEY: _password_mark(user),
        "iat": now,
        "exp": now + timedelta(seconds=PASS_SECONDS),
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(claims, Config.JWT_SECRET_KEY, algorithm="HS256")


def user_for_pass(token: str, db: Session) -> User:
    try:
        claims = jwt.decode(
            token, Config.JWT_SECRET_KEY, algorithms=["HS256"], options={"require": ["exp", "sub"]}
        )
    except jwt.PyJWTError as err:
        raise AccountError(PASS_EXPIRED) from err
    user = get_user(claims.get("sub"), db) if claims.get("type") == PASS_TYPE else None
    if user is None or not hmac.compare_digest(str(claims.get(CLAIM_KEY)), _password_mark(user)):
        raise AccountError(PASS_EXPIRED)
    return user
