"""Announcement chats: a single stream where only named posters post at the top
level, and members reply in a thread a poster opens on a post.

Decided with the slice 2 mockups (decisions 14 and 34-41): a separate kind of
chat chosen when it is made, never a silent conversion; poster is its own
permission the owner grants and takes away, with a rule cited and a log entry;
notifications start off; the audience is shown before anything is published.
"""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.models import User

from .access import log_action, member_of, need_owner, now, segments, tell_chat, visible
from .constants import (
    ACTIVE,
    KIND_ANNOUNCE,
    MEMBERS_PAGE,
    NOT_HERE,
    POSTERS_ONLY,
    THREAD_NOT_OPEN,
)
from .models import GroupChat, GroupMember, GroupMessage, GroupPoster, GroupThread
from .rules import cite


def is_announce(chat: GroupChat) -> bool:
    return chat.kind == KIND_ANNOUNCE


def refuse_in_announce(chat: GroupChat) -> None:
    """Channels and the like stay with ordinary groups."""
    if is_announce(chat):
        raise HTTPException(status_code=400, detail=NOT_HERE)


def is_poster(chat_id: int, user_id: int, db: Session) -> bool:
    return db.query(GroupPoster.id).filter_by(chat_id=chat_id, user_id=user_id).first() is not None


def need_poster(chat: GroupChat, me: User, db: Session) -> None:
    """In an announcement chat only named posters start anything at the top level."""
    if is_announce(chat) and not is_poster(chat.id, int(me.id), db):
        raise HTTPException(status_code=403, detail=POSTERS_ONLY)


def poster_ids(chat_id: int, db: Session) -> set[int]:
    return {uid for (uid,) in db.query(GroupPoster.user_id).filter_by(chat_id=chat_id)}


def add_first_poster(chat: GroupChat, user_id: int, db: Session) -> None:
    """The creator starts as a poster."""
    db.add(GroupPoster(chat_id=chat.id, user_id=user_id, granted_by=user_id, granted_at=now()))


def set_poster(
    me: User, chat: GroupChat, member: GroupMember, username: str, on: bool, rule: str | None,
    db: Session,
) -> None:  # fmt: skip
    """The owner names a poster, or takes it away under a written rule."""
    if not is_announce(chat):
        raise HTTPException(status_code=400, detail="Only announcement chats have posters")
    need_owner(member)
    them = db.query(User).filter_by(username=username).first()
    seat = member_of(chat.id, int(them.id), db) if them is not None else None
    if them is None or seat is None or seat.status != ACTIVE:
        raise HTTPException(status_code=404, detail="They're not in this chat")
    row = db.query(GroupPoster).filter_by(chat_id=chat.id, user_id=them.id).first()
    if on == (row is not None):
        return
    if on:
        db.add(GroupPoster(chat_id=chat.id, user_id=them.id, granted_by=me.id, granted_at=now()))
        log_action(chat.id, int(me.id), "poster", db, target_user_id=them.id)
    else:
        if not rule:
            raise HTTPException(status_code=400, detail="Pick the rule this is under")
        last = db.query(func.max(GroupMessage.id)).filter_by(chat_id=chat.id, sender_id=them.id)
        words = cite(chat, rule, int(last.scalar() or 0), db)
        db.delete(row)
        log_action(chat.id, int(me.id), "poster_off", db, target_user_id=them.id, rule=words)
    tell_chat(chat.id, db)
    db.commit()


def check_reply(chat: GroupChat, thread: GroupThread | None) -> None:
    """Members reply only where a poster opened a thread."""
    if is_announce(chat) and (thread is None or thread.opened_by is None):
        raise HTTPException(status_code=403, detail=THREAD_NOT_OPEN)


def open_thread(me: User, chat: GroupChat, member: GroupMember, root_id: int, db: Session) -> None:
    """A poster opens the one thread a post can have; closing it stays with admins."""
    if not is_announce(chat):
        raise HTTPException(status_code=400, detail="Threads open by themselves in this chat")
    need_poster(chat, me, db)
    root = db.get(GroupMessage, root_id)
    if (
        root is None
        or root.chat_id != chat.id
        or root.thread_of is not None
        or root.sender_id not in poster_ids(chat.id, db) | {int(me.id)}
        or not db.query(GroupMessage.id)
        .filter(GroupMessage.id == root_id, visible(segments(chat, member, db)))
        .first()
    ):
        raise HTTPException(status_code=404, detail="That post isn't here")
    thread = db.query(GroupThread).filter_by(root_id=root.id).with_for_update().first()
    if thread is None:
        thread = GroupThread(root_id=root.id, chat_id=chat.id, replies=0)
        db.add(thread)
    if thread.opened_by is not None:
        return
    thread.opened_by = me.id
    log_action(chat.id, int(me.id), "open_thread", db, message_id=root.id)
    tell_chat(chat.id, db)
    db.commit()


def audience(me: User, chat: GroupChat, db: Session) -> dict[str, Any]:
    """What a poster sees before publishing: where it goes and who gets it."""
    need_poster(chat, me, db)
    count = db.query(func.count(GroupMember.id)).filter_by(chat_id=chat.id, status=ACTIVE).scalar()
    hearing = (
        db.query(func.count(GroupMember.id))
        .filter(
            GroupMember.chat_id == chat.id,
            GroupMember.status == ACTIVE,
            GroupMember.notify == "all",
            GroupMember.user_id != me.id,
        )
        .scalar()
    )
    return {
        "chat": chat.name,
        "members": int(count or 0),
        "notified": int(hearing or 0),
        "author": me.username,
        "replies": "in a thread, if you open one" if is_announce(chat) else "anyone can reply",
    }


def search_members(
    chat: GroupChat, q: str | None, after: int | None, db: Session
) -> dict[str, Any]:
    """A page of the people in a chat, by name, for chats too big to list whole."""
    query = (
        db.query(GroupMember, User)
        .join(User, User.id == GroupMember.user_id)
        .filter(GroupMember.chat_id == chat.id, GroupMember.status == ACTIVE)
    )
    if q:
        escaped = q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.filter(func.lower(User.username).like(f"{escaped}%", escape="\\"))
    if after is not None:
        query = query.filter(GroupMember.id > after)
    rows = query.order_by(GroupMember.id).limit(MEMBERS_PAGE + 1).all()
    posters = poster_ids(chat.id, db)
    people = [
        {
            "username": user.username,
            "profile_picture_url": user.profile_picture_url,
            "role": seat.role,
            "poster": seat.user_id in posters,
            "muted_until": seat.muted_until,
        }
        for seat, user in rows[:MEMBERS_PAGE]
    ]
    more = len(rows) > MEMBERS_PAGE
    return {"members": people, "next": rows[MEMBERS_PAGE - 1][0].id if more else None}
