"""Sign-ins: staying signed in, and signing out for real.

Logging in starts a session: a random secret in a cookie that page scripts
can't read, kept here only as a hash. The browser trades it for a new
15-minute access token whenever one is needed. Each token names its session
(the "sid" claim), and every check of a token goes through this module, so
ending a session stops its tokens at once instead of when they expire.

Tokens without a "sid" are ones the app's own scripts and tests mint, and
those issued in the 15 minutes before this shipped.

An open live connection (app/realtime) is checked when it opens and lasts
until its token expires, so it can outlive its session by up to 15 minutes.
"""

import hashlib
import secrets
import time
from http import HTTPStatus
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth.constants import (
    SESSION_IDLE_SECONDS,
    SESSION_MAX_SECONDS,
    SESSION_TOKEN_BYTES,
)
from app.auth.models import User, UserSession
from app.common.auth_jwt import AuthJWT, AuthJWTException, ExpiredTokenError, session_id_of

SESSION_ENDED_MESSAGE = "You've been signed out. Please log in again."
UNKNOWN_DEVICE = "Unknown device"

# First match wins: Edge and Opera also say Chrome, and Chrome also says Safari.
_BROWSERS = (
    ("Edg", "Edge"),
    ("OPR/", "Opera"),
    ("Firefox/", "Firefox"),
    ("FxiOS/", "Firefox"),
    ("CriOS/", "Chrome"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)
# Android also says Linux, and iPhones also say Mac OS X.
_SYSTEMS = (
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("Windows", "Windows"),
    ("CrOS", "ChromeOS"),
    ("Mac OS X", "Mac"),
    ("Linux", "Linux"),
)


def device_label(user_agent: str | None) -> str:
    """ "Firefox on Linux": enough to recognise your own devices by."""
    agent = user_agent or ""
    browser = next((name for mark, name in _BROWSERS if mark in agent), None)
    system = next((name for mark, name in _SYSTEMS if mark in agent), None)
    if browser and system:
        return f"{browser} on {system}"
    return browser or system or UNKNOWN_DEVICE


def hash_secret(secret: str) -> str:
    """The secrets are long and random, so a plain hash can't be reversed."""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def new_secret() -> str:
    return secrets.token_urlsafe(SESSION_TOKEN_BYTES)


# ── Starting, renewing and ending ─────────────────────────────────────────


def start_session(user: User, user_agent: str | None, db: Session) -> tuple[UserSession, str]:
    """A new sign-in, and the secret for its cookie. Forgets the account's finished ones."""
    secret, now = new_secret(), int(time.time())
    # A token naming a forgotten session is refused, just like one naming an ended one.
    db.query(UserSession).filter(
        UserSession.user_id == user.id,
        or_(
            UserSession.ended_at.is_not(None),
            UserSession.last_used_at <= now - SESSION_IDLE_SECONDS,
            UserSession.created_at <= now - SESSION_MAX_SECONDS,
        ),
    ).delete(synchronize_session=False)
    session = UserSession(
        user_id=user.id,
        token_hash=hash_secret(secret),
        device=device_label(user_agent),
        created_at=now,
        last_used_at=now,
    )
    db.add(session)
    db.commit()
    return session, secret


def _is_live(session: UserSession | None) -> bool:
    if session is None or session.ended_at is not None:
        return False
    now = time.time()
    return (
        session.last_used_at + SESSION_IDLE_SECONDS > now
        and session.created_at + SESSION_MAX_SECONDS > now
    )


def session_for(secret: str | None, db: Session) -> UserSession | None:
    """The live session a cookie belongs to, or None."""
    if not secret:
        return None
    session = db.query(UserSession).filter_by(token_hash=hash_secret(secret)).first()
    return session if _is_live(session) else None


def renew(secret: str | None, db: Session) -> tuple[User, UserSession] | None:
    """Mark the cookie's session as used now. None if it's no longer good."""
    session = session_for(secret, db)
    if session is None:
        return None
    user = db.get(User, session.user_id)
    if user is None:
        return None
    session.last_used_at = int(time.time())
    db.commit()
    return user, session


def live_sessions(user: User, db: Session) -> list[UserSession]:
    """Most recently used first."""
    rows = (
        db.query(UserSession)
        .filter_by(user_id=user.id, ended_at=None)
        .order_by(UserSession.last_used_at.desc(), UserSession.id.desc())
        .all()
    )
    return [row for row in rows if _is_live(row)]


def end_session(session_id: int, user: User, db: Session) -> bool:
    """End one of your own sessions. False if you have no such live session."""
    ended = (
        db.query(UserSession)
        .filter_by(id=session_id, user_id=user.id, ended_at=None)
        .update({UserSession.ended_at: int(time.time())})
    )
    db.commit()
    return bool(ended)


def end_session_of(secret: str | None, db: Session) -> None:
    """End the sign-in a cookie belongs to, if there is one."""
    if secret:
        db.query(UserSession).filter_by(token_hash=hash_secret(secret), ended_at=None).update(
            {UserSession.ended_at: int(time.time())}
        )
        db.commit()


def end_all_sessions(user: User, db: Session, keep: int | None = None) -> None:
    """Sign out everywhere, except the session `keep`. The caller commits."""
    rows = db.query(UserSession).filter_by(user_id=user.id, ended_at=None)
    if keep is not None:
        rows = rows.filter(UserSession.id != keep)
    rows.update({UserSession.ended_at: int(time.time())}, synchronize_session="fetch")


# ── Checking tokens ───────────────────────────────────────────────────────


def _require_live(session_id: int | None, db: Session) -> None:
    if session_id is not None and not _is_live(db.get(UserSession, session_id)):
        raise ExpiredTokenError(HTTPStatus.UNAUTHORIZED, SESSION_ENDED_MESSAGE)


def require_token(authorize: AuthJWT, db: Session) -> None:
    """401 unless the request carries a good token of a session that hasn't ended."""
    authorize.jwt_required()
    _require_live(authorize.get_session_id(), db)


def read_token(authorize: AuthJWT, db: Session) -> None:
    """Allow anonymous requests, but refuse a bad or signed-out token."""
    authorize.jwt_optional()
    _require_live(authorize.get_session_id(), db)


def live_claims(token: str, db: Session) -> dict[str, Any] | None:
    """The claims of a token sent outside the header, or None if it's no good."""
    try:
        claims = AuthJWT().get_raw_jwt(token)
        _require_live(session_id_of(claims), db)
    except AuthJWTException:
        return None
    return claims
