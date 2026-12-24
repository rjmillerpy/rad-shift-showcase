"""Notifications: quiet by default, grouped, and never from people you've blocked.

Nothing here pushes to a phone or sends email; the bell counts and the
live socket are all. Likes and reposts on one post group into one line
("ann and 4 others liked your post"). Each kind can be turned off, and
repeats (like, unlike, like again) don't make a second row while the
first is unread.
"""

import time
from collections.abc import Iterable
from typing import Any

from sqlalchemy.orm import Session

from app.auth.models import User
from app.blocks.service import blocked_either_way, is_blocked
from app.groups.models import GroupChat
from app.realtime.bus import publish

from .models import Notification

KINDS = (
    "like",
    "reaction",
    "repost",
    "reply",
    "follow",
    "message_request",
    "chat_invite",
    "chat_mention",
    "chat_event",  # an event you answered changed time or place: check your answer
)
# What a moderator or a chat's admins did to you. Always delivered, whoever
# has blocked whom: nobody is acted on without being told (app/moderation).
NOTICES = ("moderation", "chat_action")
GROUPED_KINDS = frozenset({"like", "reaction", "repost"})
PAGE_ROWS = 300
MAX_GROUPS = 50
KEEP_DAYS = 90


def kinds_off(user: User) -> set[str]:
    off = user.notifications_off
    return {k for k in off if k in KINDS} if isinstance(off, list) else set()


def notify(
    db: Session,
    recipient_id: int,
    actor: User,
    kind: str,
    post_id: int | None = None,
    group_chat_id: int | None = None,
) -> None:
    """Add a notification (the caller commits). Silently skips the ones nobody should get."""
    if kind not in KINDS or recipient_id == actor.id:
        return
    recipient = db.get(User, recipient_id)
    if recipient is None or recipient.is_hidden or kind in kinds_off(recipient):
        return
    if is_blocked(recipient_id, int(actor.id), db):
        return
    repeat = (
        db.query(Notification.id)
        .filter_by(
            user_id=recipient_id,
            actor_id=actor.id,
            kind=kind,
            post_id=post_id,
            group_chat_id=group_chat_id,
            read_at=None,
        )
        .first()
    )
    if repeat is not None:
        return
    db.add(
        Notification(
            user_id=recipient_id,
            actor_id=actor.id,
            kind=kind,
            post_id=post_id,
            group_chat_id=group_chat_id,
            created_at=int(time.time()),
        )
    )
    publish(db, [recipient_id], {"type": "notification", "kind": kind})


def give_notice(db: Session, user_id: int, kind: str, group_chat_id: int | None = None) -> None:
    """Tell someone they were acted on (the caller commits). The notice names
    no moderator: it leads to a page with the rule and how to contest it."""
    if kind not in NOTICES:
        raise ValueError(f"not a notice: {kind}")
    db.add(
        Notification(
            user_id=user_id,
            actor_id=user_id,
            kind=kind,
            group_chat_id=group_chat_id,
            created_at=int(time.time()),
        )
    )
    publish(db, [user_id], {"type": "notification", "kind": kind})


def unread_count(user: User, db: Session) -> int:
    hidden = blocked_either_way(int(user.id), db)
    query = db.query(Notification.id).filter(
        Notification.user_id == user.id, Notification.read_at.is_(None)
    )
    if hidden:
        query = query.filter(Notification.actor_id.not_in(hidden))
    return query.count()


def _group_key(row: Notification) -> tuple[Any, ...]:
    if row.kind in GROUPED_KINDS:
        return (row.kind, row.post_id)
    if row.kind == "chat_mention":
        return (row.kind, row.group_chat_id)
    return (row.kind, row.post_id, row.id)


def grouped(user: User, db: Session) -> list[dict[str, Any]]:
    """Newest first; likes and reposts on the same post folded together."""
    hidden = blocked_either_way(int(user.id), db)
    query: Any = (
        db.query(Notification, User.username, GroupChat.name)
        .join(User, User.id == Notification.actor_id)
        .outerjoin(GroupChat, GroupChat.id == Notification.group_chat_id)
        .filter(Notification.user_id == user.id, ~User.is_hidden)
    )
    if hidden:
        query = query.filter(Notification.actor_id.not_in(hidden))
    rows = (
        query.order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(PAGE_ROWS)
        .all()
    )
    groups: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row, username, chat_name in rows:
        key = _group_key(row)
        group = groups.get(key)
        if group is None:
            if len(groups) >= MAX_GROUPS:
                continue
            group = groups[key] = {
                "kind": row.kind,
                "post_id": row.post_id,
                "group_chat_id": row.group_chat_id,
                "group_chat_name": chat_name,
                "actors": [],
                "actor_count": 0,
                "latest_at": row.created_at,
                "unread": False,
            }
        group["actor_count"] += 1
        if len(group["actors"]) < 3 and username not in group["actors"]:
            group["actors"].append(username)
        group["unread"] = group["unread"] or row.read_at is None
    return list(groups.values())


def mark_all_read(user: User, db: Session) -> None:
    db.query(Notification).filter(
        Notification.user_id == user.id, Notification.read_at.is_(None)
    ).update({"read_at": int(time.time())}, synchronize_session=False)
    db.commit()


def set_kinds_off(user: User, off: Iterable[str], db: Session) -> list[str]:
    chosen = sorted({k for k in off if k in KINDS})
    user.notifications_off = chosen  # type: ignore[assignment]
    db.commit()
    return chosen


def purge_old(db: Session, now: int | None = None) -> int:
    cutoff = (now or int(time.time())) - KEEP_DAYS * 86_400
    gone = (
        db.query(Notification)
        .filter(Notification.created_at < cutoff)
        .delete(synchronize_session=False)
    )
    db.commit()
    return int(gone)
