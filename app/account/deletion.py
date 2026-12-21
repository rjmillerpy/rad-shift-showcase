"""Deleting an account: asked for with the password, 30 days to change your
mind (signing in again cancels it), then erased as app/account/data_map.py says.

The account's row stays, emptied, so moderation records still point at
something: no name, email, password, profile or settings are left on it.
"""

import secrets
import time
from typing import Any, cast

from sqlalchemy import ColumnElement, Table, delete, func, select, update
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.recovery import AccountError
from app.auth.sessions import end_all_sessions
from app.common.db import Base
from app.common.hidden_rows import INCLUDE_REMOVED
from app.common.s3 import delete_public_object
from app.posts.models import PostLaugh, PostLike, PostModel, PostSave, PostShare, Repost
from app.posts.purge import _files, _still_used, purge_deleted
from app.ratelimit.models import RateLimitWindow

from .data_map import Action, places

GRACE_SECONDS = 30 * 24 * 60 * 60
BATCH = 20
_SEE_ALL = {INCLUDE_REMOVED: True}

# Post counters kept on the post, from the tables that hold the reactions.
_COUNTERS: tuple[tuple[str, Any, Any], ...] = (
    ("likes", PostLike, PostLike.post_id),
    ("laughs", PostLaugh, PostLaugh.post_id),
    ("saves", PostSave, PostSave.post_id),
    ("shares", PostShare, PostShare.post_id),
    ("reposts", Repost, Repost.original_post_id),
)


def request_deletion(user: User, password: str, db: Session) -> int:
    """Schedule the account for erasing and sign it out everywhere; returns when."""
    if not user.check_password(password):
        raise AccountError("That password isn't right.")
    if user.deletion_requested_at is None:
        user.deletion_requested_at = int(time.time())
    end_all_sessions(user, db)
    db.commit()
    return int(user.deletion_requested_at) + GRACE_SECONDS


def cancel_deletion(user: User, db: Session) -> bool:
    """Signing in again keeps the account. True if a deletion was waiting."""
    if user.deletion_requested_at is None or user.deleted_at is not None:
        return False
    user.deletion_requested_at = None
    db.commit()
    return True


def tidy(db: Session) -> None:
    """The hourly janitor's work: erase deleted posts, blogs and accounts once due."""
    purge_deleted(db)
    erase_due_accounts(db)


def erase_due_accounts(db: Session) -> int:
    due = (
        db.query(User)
        .filter(
            cast(
                ColumnElement[bool], User.deletion_requested_at < int(time.time()) - GRACE_SECONDS
            ),
            User.deleted_at.is_(None),
        )
        .order_by(User.id)
        .limit(BATCH)
        .all()
    )
    for user in due:
        erase_account(user, db)
    return len(due)


def erase_account(user: User, db: Session) -> None:
    uid = int(user.id)
    files = _account_files(user, db)
    reacted = _reacted_post_ids(uid, db)
    _forget_rate_limits(str(user.username), db)
    for place in places(Action.DETACH):
        column = _table(place.table).c[place.column]
        db.execute(update(column.table).where(column == uid).values({column.name: None}))
    for place in places(Action.ERASE):
        column = _table(place.table).c[place.column]
        _erase_rows(column.table, column == uid, db)
    _recount(reacted - _gone(reacted, db), db)
    _empty(user)
    db.commit()
    for url in files:
        if not _still_used(url, db):
            delete_public_object(url)


# ── Rows ──────────────────────────────────────────────────────────────────


def _table(name: str) -> Table:
    return Base.metadata.tables[name]


def _erase_rows(table: Table, where: Any, db: Session) -> None:
    """Delete rows, and first whatever refers to them: rows that only make sense
    with them go too; other people's rows (a reply, a report) lose the link."""
    for fk in _references_to(table):
        if fk.parent.table.name == "users":
            continue
        targets = [row[0] for row in db.execute(select(fk.column).where(where), _SEE_ALL)]
        if not targets:
            continue
        refers = fk.parent.in_(targets)
        if fk.parent.nullable:
            db.execute(update(fk.parent.table).where(refers).values({fk.parent.name: None}))
        else:
            _erase_rows(fk.parent.table, refers, db)
    db.execute(delete(table).where(where), execution_options=_SEE_ALL)


def _references_to(table: Table) -> list[Any]:
    return [
        fk
        for other in Base.metadata.tables.values()
        for fk in other.foreign_keys
        if fk.column.table is table
    ]


def _reacted_post_ids(uid: int, db: Session) -> set[int]:
    ids: set[int] = set()
    for _, model, post_id in _COUNTERS:
        ids |= {row[0] for row in db.query(post_id).filter(model.user_id == uid)}
    return ids


def _gone(post_ids: set[int], db: Session) -> set[int]:
    left: Any = db.query(PostModel.id).filter(PostModel.id.in_(post_ids))
    return post_ids - {row[0] for row in left.execution_options(**_SEE_ALL)}


def _recount(post_ids: set[int], db: Session) -> None:
    for name, _model, post_id in _COUNTERS:
        count = select(func.count()).where(post_id == PostModel.id).scalar_subquery()
        db.query(PostModel).filter(PostModel.id.in_(post_ids)).execution_options(**_SEE_ALL).update(
            {getattr(PostModel, name): count}, synchronize_session=False
        )


def _forget_rate_limits(username: str, db: Session) -> None:
    pattern = f"%:user:{_escaped(username)}"
    db.query(RateLimitWindow).filter(RateLimitWindow.key.like(pattern, escape="\\")).delete(
        synchronize_session=False
    )


def _escaped(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# ── Files ─────────────────────────────────────────────────────────────────


def _account_files(user: User, db: Session) -> set[str]:
    uid = int(user.id)
    files = {str(url) for url in (user.profile_picture_url, user.banner_url) if url}
    posts = db.query(PostModel).filter(PostModel.user_id == uid).execution_options(**_SEE_ALL)
    for post in posts:
        files |= _files(post)
    for name, owner, column in (
        ("stories", "user_id", "image_url"),
        ("group_messages", "sender_id", "image_url"),
        ("widgets", "author_id", "thumbnail_url"),
    ):
        table = _table(name)
        rows = db.execute(select(table.c[column]).where(table.c[owner] == uid), _SEE_ALL)
        files |= {str(row[0]) for row in rows if row[0]}
    return files


# ── The emptied account ───────────────────────────────────────────────────

_KEPT = {"id", "is_banned"}


def _empty(user: User) -> None:
    for column in User.__table__.columns:
        if column.name not in _KEPT and column.nullable:
            setattr(user, column.name, None)
    # nosemgrep: python.django.security.audit.unvalidated-password.unvalidated-password - 32 random bytes, never shown; not Django
    user.set_password(secrets.token_urlsafe(32))
    emptied = {
        "username": f"deleted-{secrets.token_hex(8)}",
        "email_verified": False,
        "is_admin": False,
        "dunk_mode": False,
        "deleted_at": int(time.time()),
    }
    for name, value in emptied.items():
        setattr(user, name, value)
