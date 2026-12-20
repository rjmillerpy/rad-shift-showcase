"""Changing a password or email address, and getting back in without the password.

Links sent by email work once, for a short time, and only a hash of each is
kept. Changing the password or the address cancels every link still waiting,
so nobody who started one earlier can finish it afterwards.
"""

import logging
import time
from enum import StrEnum

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.constants import (
    EMAIL_CHANGE_EXPIRY_SECONDS,
    MAX_ACCOUNT_LINKS_PER_HOUR,
    PASSWORD_RESET_EXPIRY_SECONDS,
)
from app.auth.models import AccountLink, User
from app.auth.service import is_email, mark_verified, password_problem
from app.auth.sessions import end_all_sessions, hash_secret, new_secret

logger = logging.getLogger(__name__)

HOUR = 3600
DEAD_LINK = "This link has expired or was already used. Please ask for a new one."
WRONG_PASSWORD = "That isn't your current password"  # nosec B105 - a message, not a secret
EMAIL_TAKEN = "Email already registered"
TOO_MANY_LINKS = "Too many emails sent. Please try again in an hour."


class LinkKind(StrEnum):
    PASSWORD_RESET = "password_reset"  # nosec B105 - a kind of link, not a secret
    EMAIL_CHANGE = "email_change"


_LIFETIME = {
    LinkKind.PASSWORD_RESET: PASSWORD_RESET_EXPIRY_SECONDS,
    LinkKind.EMAIL_CHANGE: EMAIL_CHANGE_EXPIRY_SECONDS,
}


class AccountError(Exception):
    """The request can't be done; the message is for the person asking."""


# ── Links ─────────────────────────────────────────────────────────────────


def _new_link(user: User, kind: LinkKind, db: Session, new_email: str | None = None) -> str | None:
    """The secret for a new link, or None if this account has had too many lately."""
    now = int(time.time())
    links = db.query(AccountLink).filter_by(user_id=user.id, kind=kind)
    if links.filter(AccountLink.created_at > now - HOUR).count() >= MAX_ACCOUNT_LINKS_PER_HOUR:
        return None
    # Past the hour they still count for, and no longer usable.
    links.filter(AccountLink.created_at <= now - HOUR, AccountLink.expires_at <= now).delete()
    secret = new_secret()
    db.add(
        AccountLink(
            user_id=user.id,
            kind=kind,
            token_hash=hash_secret(secret),
            new_email=new_email,
            created_at=now,
            expires_at=now + _LIFETIME[kind],
        )
    )
    db.commit()
    return secret


def _use_link(secret: str, kind: LinkKind, db: Session) -> tuple[User, AccountLink]:
    """Claim a link. One UPDATE decides, so two clicks at once can't both win."""
    now = int(time.time())
    claimed = (
        db.query(AccountLink)
        .filter_by(token_hash=hash_secret(secret), kind=kind, used_at=None)
        .filter(AccountLink.expires_at > now)
        .update({AccountLink.used_at: now}, synchronize_session=False)
    )
    link = db.query(AccountLink).filter_by(token_hash=hash_secret(secret)).first()
    user = db.get(User, link.user_id) if link else None
    if not claimed or link is None or user is None:
        db.rollback()
        raise AccountError(DEAD_LINK)
    return user, link


def _cancel_links(user: User, db: Session) -> None:
    db.query(AccountLink).filter_by(user_id=user.id, used_at=None).update(
        {AccountLink.used_at: int(time.time())}, synchronize_session=False
    )


# ── Passwords ─────────────────────────────────────────────────────────────


def start_password_reset(email: str, db: Session) -> list[tuple[str, str, str]]:
    """(address, username, secret) for each email to send; empty for an unknown address.

    Addresses were never compared without case, so one can match two accounts.
    """
    users = db.query(User).filter(func.lower(User.email) == email.strip().lower()).all()
    found = []
    for user in users:
        secret = _new_link(user, LinkKind.PASSWORD_RESET, db)
        if secret and user.email:
            found.append((str(user.email), str(user.username), secret))
    return found


def _set_password(user: User, password: str, db: Session) -> None:
    if problem := password_problem(password):
        raise AccountError(problem)
    # nosemgrep: python.django.security.audit.unvalidated-password.unvalidated-password - checked above; not Django
    user.set_password(password)
    _cancel_links(user, db)


def finish_password_reset(secret: str, password: str, db: Session) -> User:
    """Set the new password and sign the account out everywhere."""
    if problem := password_problem(password):  # before the link is used up
        raise AccountError(problem)
    user, _ = _use_link(secret, LinkKind.PASSWORD_RESET, db)
    _set_password(user, password, db)
    end_all_sessions(user, db)
    # The link reached this address, which is what verifying it proves.
    mark_verified(user)
    db.commit()
    logger.info("Sign-in reset by email for user %s", user.id)
    return user


def change_password(user: User, current: str, new: str, keep: int | None, db: Session) -> None:
    """Every sign-in ends except `keep`, the one making the change."""
    if not user.check_password(current):
        raise AccountError(WRONG_PASSWORD)
    _set_password(user, new, db)
    end_all_sessions(user, db, keep=keep)
    db.commit()
    logger.info("Sign-in changed by user %s", user.id)


# ── Email address ─────────────────────────────────────────────────────────


def _email_taken(email: str, user: User, db: Session) -> bool:
    same = db.query(User).filter(func.lower(User.email) == email.lower(), User.id != user.id)
    return same.first() is not None


def start_email_change(user: User, email: str, password: str, db: Session) -> str:
    """The secret for the link sent to the new address. Nothing changes until it's opened."""
    if not user.check_password(password):
        raise AccountError(WRONG_PASSWORD)
    if not is_email(email):
        raise AccountError("A valid email address is required")
    if email == user.email:
        raise AccountError("That's already your email address")
    if _email_taken(email, user, db):
        raise AccountError(EMAIL_TAKEN)
    secret = _new_link(user, LinkKind.EMAIL_CHANGE, db, new_email=email)
    if secret is None:
        raise AccountError(TOO_MANY_LINKS)
    return secret


def finish_email_change(secret: str, db: Session) -> tuple[User, str | None]:
    """Switch to the confirmed address. Returns the old one too, to tell it."""
    user, link = _use_link(secret, LinkKind.EMAIL_CHANGE, db)
    if link.new_email is None or _email_taken(link.new_email, user, db):
        db.rollback()
        raise AccountError(EMAIL_TAKEN)
    previous = str(user.email) if user.email else None
    mark_verified(user, link.new_email)
    _cancel_links(user, db)
    try:
        db.commit()
    except IntegrityError as err:  # somebody took it a moment ago
        db.rollback()
        raise AccountError(EMAIL_TAKEN) from err
    logger.info("Email address changed for user %s", user.id)
    return user, previous
