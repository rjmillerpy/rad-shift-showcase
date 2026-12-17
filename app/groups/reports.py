"""Reporting a message, a person or a whole chat to RadShift's moderators.

Moderators can't browse chats. A report carries the messages around what
was reported, limited to what the reporter could read themselves, and that
copy is all a moderator sees.
"""

import time
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.admin.models import ReportTarget
from app.admin.reports import file_report
from app.auth.models import User

from .access import member_of, segments, visible
from .constants import KIND_POST, REPORT_CONTEXT
from .messages import seen_message
from .models import GroupChat, GroupMember, GroupMessage


def _line(message: GroupMessage, name: str | None, marked: bool) -> str:
    at = time.strftime("%Y-%m-%d %H:%M", time.gmtime(message.created_at))
    words = message.text or ""
    if message.kind == KIND_POST:
        words = f"{words} [post #{message.post_id}]".strip()
    if message.image_url:
        words = f"{words} [picture: {message.image_url}]".strip()
    gone = " (deleted)" if message.deleted_at else " (removed)" if message.removed_at else ""
    return f"{'>>> ' if marked else ''}[{at}] {name or 'RadShift'}{gone}: {words}"


def _transcript(
    chat: GroupChat, member: GroupMember, db: Session, *, around: int | None = None,
    by: int | None = None,
) -> str:  # fmt: skip
    """The reported message and 20 either side, or the latest 40 (by one person, if given)."""
    base: Any = (
        db.query(GroupMessage, User.username)
        .outerjoin(User, User.id == GroupMessage.sender_id)
        .filter(visible(segments(chat, member, db)))
    )
    newest_first = GroupMessage.id.desc()
    if around is not None:
        before = base.filter(GroupMessage.id <= around).order_by(newest_first)
        after = base.filter(GroupMessage.id > around).order_by(GroupMessage.id)
        rows = [*reversed(before.limit(REPORT_CONTEXT + 1).all()), *after.limit(REPORT_CONTEXT)]
    else:
        if by is not None:
            base = base.filter(GroupMessage.sender_id == by)
        rows = list(reversed(base.order_by(newest_first).limit(2 * REPORT_CONTEXT).all()))
    return "\n".join(_line(m, name, m.id == around) for m, name in rows)


def report_message(
    me: User, chat: GroupChat, member: GroupMember, message_id: int, reason: str, db: Session
) -> str:
    message = seen_message(chat, member, message_id, db)
    if message.sender_id is None or message.sender_id == me.id:
        raise HTTPException(status_code=400, detail="You can't report that message")
    return file_report(
        ReportTarget.CHAT_MESSAGE, message.id, me, reason, db,
        owner_id=message.sender_id, group_chat_id=message.chat_id,
        evidence=_transcript(chat, member, db, around=message.id),
    )  # fmt: skip


def report_member(
    me: User, chat: GroupChat, member: GroupMember, username: str, reason: str, db: Session
) -> str:
    them = db.query(User).filter_by(username=username).first()
    if them is None or them.id == me.id or member_of(chat.id, int(them.id), db) is None:
        raise HTTPException(status_code=404, detail="They're not in this chat")
    return file_report(
        ReportTarget.CHAT_MEMBER, int(them.id), me, reason, db,
        group_chat_id=chat.id, evidence=_transcript(chat, member, db, by=int(them.id)),
    )  # fmt: skip


def report_chat(me: User, chat: GroupChat, member: GroupMember, reason: str, db: Session) -> str:
    return file_report(
        ReportTarget.CHAT, chat.id, me, reason, db, evidence=_transcript(chat, member, db)
    )
