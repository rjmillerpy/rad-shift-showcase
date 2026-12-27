"""The catch-up digest (slice 3): only after an unusually busy stretch.

Opening a chat with 500 or more unread messages offers one quiet card that can
expand into a short digest: pins, the polls and events posted since, and the
busiest threads. Under 500 there is nothing. No badge, no push, no streak, and
only what this member can read.
"""

from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.models import User

from .access import now, segments, visible
from .constants import CATCH_UP_EACH, CATCH_UP_FROM, CATCH_UP_THREADS, KIND_EVENT, KIND_POLL
from .models import GroupChat, GroupEvent, GroupMember, GroupMessage, GroupPoll
from .tools import pinned, tools_of

SNIPPET = 140


def _snippet(text: str | None) -> str:
    words = " ".join((text or "").split())
    return words if len(words) <= SNIPPET else words[: SNIPPET - 1] + "…"


def catch_up(me: User, chat: GroupChat, member: GroupMember, db: Session) -> dict[str, Any]:
    seen = visible(segments(chat, member, db))
    since = member.last_read_id or 0
    unread_rows = db.query(GroupMessage).filter(
        seen,
        GroupMessage.id > since,
        GroupMessage.sender_id != me.id,
        GroupMessage.deleted_at.is_(None),
        GroupMessage.removed_at.is_(None),
    )
    unread = unread_rows.count()
    if unread < CATCH_UP_FROM:
        return {"unread": unread, "digest": None}
    return {"unread": unread, "digest": _digest(chat, member, seen, since, db)}


def _digest(chat: GroupChat, member: GroupMember, seen: Any, since: int, db: Session) -> dict[str, Any]:  # fmt: skip
    live = (GroupMessage.deleted_at.is_(None), GroupMessage.removed_at.is_(None))
    pins = pinned(chat, member, None, db)[:CATCH_UP_EACH] if tools_of(chat.id, db).pins else []
    names = {
        int(u.id): str(u.username)
        for u in db.query(User).filter(User.id.in_({m.sender_id for m in pins if m.sender_id}))
    }
    polls = (
        db.query(GroupMessage, GroupPoll)
        .join(GroupPoll, GroupPoll.message_id == GroupMessage.id)
        .filter(seen, GroupMessage.id > since, GroupMessage.kind == KIND_POLL, *live)
        .order_by(GroupMessage.id.desc())
        .limit(CATCH_UP_EACH)
        .all()
    )
    events = (
        db.query(GroupMessage, GroupEvent)
        .join(GroupEvent, GroupEvent.message_id == GroupMessage.id)
        .filter(seen, GroupMessage.id > since, GroupMessage.kind == KIND_EVENT, *live)
        .filter(GroupEvent.cancelled_at.is_(None))
        .order_by(GroupEvent.starts_at)
        .limit(CATCH_UP_EACH)
        .all()
    )
    busiest = (
        db.query(GroupMessage.thread_of, func.count(GroupMessage.id).label("n"))
        .filter(seen, GroupMessage.id > since, GroupMessage.thread_of.is_not(None), *live)
        .group_by(GroupMessage.thread_of)
        .order_by(func.count(GroupMessage.id).desc(), GroupMessage.thread_of.desc())
        .limit(CATCH_UP_THREADS)
        .all()
    )
    roots = {
        m.id: m
        for m in db.query(GroupMessage).filter(
            GroupMessage.id.in_([r for r, _ in busiest]), seen, *live
        )
    }
    at = now()
    return {
        "pins": [
            {"message_id": m.id, "username": names.get(m.sender_id or 0), "text": _snippet(m.text)}
            for m in pins
        ],
        "polls": [
            {
                "message_id": m.id,
                "question": m.text,
                "closes_at": p.closes_at,
                "closed": p.cancelled_at is not None or p.closes_at <= at,
            }
            for m, p in polls
        ],  # fmt: skip
        "events": [
            {"message_id": m.id, "title": e.title, "starts_at": e.starts_at} for m, e in events
        ],
        "threads": [
            {"root_id": root, "text": _snippet(roots[root].text), "replies": n}
            for root, n in busiest
            if root in roots
        ],
    }
