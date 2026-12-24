"""Who may open a chat, what they may read, and who outranks whom."""

import time
from collections.abc import Iterable
from typing import Any

from fastapi import HTTPException
from sqlalchemy import ColumnElement, and_, func, or_
from sqlalchemy.orm import Session

from app.auth.models import User
from app.realtime.bus import publish

from .constants import (
    ACTIVE,
    ADMINS_ONLY,
    ANNOUNCE_MAX_MEMBERS,
    CLUB_MAX_MEMBERS,
    KIND_ANNOUNCE,
    KIND_SYSTEM,
    MAX_CHATS,
    MAX_HISTORY_SEGMENTS,
    MAX_MEMBERS,
    NOT_FOUND,
    OWNER_ONLY,
    RANK,
    ROLE_ADMIN,
    ROLE_MEMBER,
    ROLE_OWNER,
    TOO_MANY_CHATS,
)
from .models import GroupAction, GroupBan, GroupChat, GroupMember, GroupMessage

Segment = tuple[int, int, int | None]  # chat id, after this message, up to this one


def now() -> int:
    return int(time.time())


def member_of(chat_id: int, user_id: int, db: Session) -> GroupMember | None:
    return db.query(GroupMember).filter_by(chat_id=chat_id, user_id=user_id).first()


def live_ban(chat_id: int, user_id: int, db: Session) -> GroupBan | None:
    return (
        db.query(GroupBan)
        .filter(
            GroupBan.chat_id == chat_id,
            GroupBan.user_id == user_id,
            GroupBan.lifted_at.is_(None),
            or_(GroupBan.expires_at.is_(None), GroupBan.expires_at > now()),
        )
        .order_by(GroupBan.id.desc())
        .first()
    )


def until_text(at: int | None) -> str:
    return (
        "permanently" if at is None else time.strftime("until %d %b %Y %H:%M UTC", time.gmtime(at))
    )


def ban_notice(chat: GroupChat, ban: GroupBan) -> str:
    """Nobody is removed without being told the rule and the end date."""
    return f"You're banned from {chat.name} {until_text(ban.expires_at)}. The rule: {ban.rule}"


def my_chat(me: User, chat_id: int, db: Session) -> tuple[GroupChat, GroupMember]:
    """The chat and my membership; 404 if I'm not in it, or 403 saying why I was banned."""
    chat = db.get(GroupChat, chat_id)
    if chat is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    member = member_of(chat_id, int(me.id), db)
    if member is None or member.status != ACTIVE or chat.ended_at is not None:
        ban = live_ban(chat_id, int(me.id), db) if member is not None else None
        if ban is not None:
            raise HTTPException(status_code=403, detail=ban_notice(chat, ban))
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return chat, member


def locked_chat(chat_id: int, db: Session) -> GroupChat:
    """The chat's row, locked until commit: joins, bans and votes take turns."""
    chat = db.query(GroupChat).filter(GroupChat.id == chat_id).with_for_update().first()
    if chat is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return chat


def need_admin(member: GroupMember) -> None:
    if RANK[member.role] < RANK[ROLE_ADMIN]:
        raise HTTPException(status_code=403, detail=ADMINS_ONLY)


def need_owner(member: GroupMember) -> None:
    if member.role != ROLE_OWNER:
        raise HTTPException(status_code=403, detail=OWNER_ONLY)


def outranks(actor: GroupMember, target: GroupMember | None) -> bool:
    """Admins act on members, the owner on anyone else. Someone who left counts as a member."""
    role = target.role if target is not None and target.status == ACTIVE else ROLE_MEMBER
    return RANK[actor.role] > RANK[role]


def active_members(chat_id: int, db: Session) -> list[GroupMember]:
    return (
        db.query(GroupMember)
        .filter_by(chat_id=chat_id, status=ACTIVE)
        .order_by(GroupMember.joined_at, GroupMember.id)
        .all()
    )


def active_ids(chat_id: int, db: Session) -> list[int]:
    return [m.user_id for m in active_members(chat_id, db)]


def member_limit(chat: GroupChat) -> int:
    """How many people the chat can hold: a reading club stays small."""
    if chat.club_post_id is not None:
        return CLUB_MAX_MEMBERS
    return ANNOUNCE_MAX_MEMBERS if chat.kind == KIND_ANNOUNCE else MAX_MEMBERS


def member_count(chat_id: int, db: Session) -> int:
    return db.query(GroupMember.id).filter_by(chat_id=chat_id, status=ACTIVE).count()


def check_room(me: User, db: Session) -> None:
    """Refuse someone already in the most chats a person can be in."""
    mine = (
        db.query(GroupMember.id)
        .join(GroupChat, GroupChat.id == GroupMember.chat_id)
        .filter(
            GroupMember.user_id == me.id,
            GroupMember.status == ACTIVE,
            GroupChat.ended_at.is_(None),
        )
        .count()
    )
    if mine >= MAX_CHATS:
        raise HTTPException(status_code=400, detail=TOO_MANY_CHATS)


def latest_message_id(chat_id: int, db: Session) -> int:
    top = db.query(func.max(GroupMessage.id)).filter(GroupMessage.chat_id == chat_id).scalar()
    return int(top or 0)


def segments(chat: GroupChat, member: GroupMember, db: Session) -> list[Segment]:
    """What this member may read.

    After a revival the old messages come back only once everyone who
    returned has agreed; until then everyone sees just what came after.
    """
    mine: list[Segment] = [(int(c), int(a), u) for c, a, u in member.history]
    if chat.revived_after is None:
        return mine
    refused = (
        db.query(GroupMember.id)
        .filter_by(chat_id=chat.id, status=ACTIVE, shares_history=False)
        .first()
    )
    if refused is None:
        return mine
    floor = chat.revived_after
    return [(c, max(a, floor), u) for c, a, u in mine if c == chat.id]


def forked_history(
    old: GroupChat, member: GroupMember, new: GroupChat, db: Session
) -> list[Segment]:
    """What they could read in the old chat up to the fork, then everything in the new one."""
    point = new.fork_point or 0
    kept = [(c, a, point if u is None else min(u, point)) for c, a, u in segments(old, member, db)]
    return [*kept[-MAX_HISTORY_SEGMENTS:], (new.id, 0, None)]


def visible(parts: Iterable[Segment]) -> ColumnElement[bool]:
    clauses = []
    for chat_id, after, upto in parts:
        clause = and_(GroupMessage.chat_id == chat_id, GroupMessage.id > after)
        clauses.append(clause if upto is None else and_(clause, GroupMessage.id <= upto))
    return or_(False, *clauses)


def can_see(parts: Iterable[Segment], message: GroupMessage) -> bool:
    return any(
        message.chat_id == c and message.id > a and (u is None or message.id <= u)
        for c, a, u in parts
    )


def tell_chat(chat_id: int, db: Session, also: Iterable[int] = ()) -> None:
    """Queue the live hint "something changed in this chat" for everyone in it."""
    publish(db, [*active_ids(chat_id, db), *also], {"type": "group", "chat_id": chat_id})


def say(chat: GroupChat, text: str, db: Session) -> GroupMessage:
    """A line from the chat itself ("ann changed the rules")."""
    message = GroupMessage(
        chat_id=chat.id, sender_id=None, kind=KIND_SYSTEM, text=text, created_at=now()
    )
    db.add(message)
    chat.last_message_at = message.created_at
    db.flush()
    return message


def log_action(chat_id: int, actor_id: int | None, action: str, db: Session, **fields: Any) -> None:
    """Write to the mod log every member can read (the caller commits)."""
    db.add(
        GroupAction(chat_id=chat_id, actor_id=actor_id, action=action, created_at=now(), **fields)
    )
