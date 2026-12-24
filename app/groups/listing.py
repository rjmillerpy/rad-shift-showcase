"""My chats with their unread counts, and one chat in detail."""

from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.models import User
from app.blocks.service import blocked_either_way

from .access import active_members, member_count, segments
from .announce import is_announce, poster_ids
from .constants import (
    ACTIVE,
    KIND_POST,
    KIND_SYSTEM,
    MAX_CHATS,
    ROLE_MEMBER,
    STAFF_SHOWN,
    VOTE_MIN_MEMBERS,
)
from .messages import QUOTE_CHARS, _state
from .models import GroupChat, GroupMember, GroupMessage
from .rules import current_rules


def my_chats(me: User, db: Session) -> list[dict[str, Any]]:
    rows = (
        db.query(GroupChat, GroupMember)
        .join(GroupMember, GroupMember.chat_id == GroupChat.id)
        .filter(
            GroupMember.user_id == me.id,
            GroupMember.status == ACTIVE,
            GroupChat.ended_at.is_(None),
        )
        .order_by(GroupChat.last_message_at.desc(), GroupChat.id.desc())
        .limit(MAX_CHATS)
        .all()
    )
    ids = [chat.id for chat, _ in rows]
    hidden = blocked_either_way(int(me.id), db)
    unread = _unread(me, ids, hidden, db)
    counts = _count_members(ids, db)
    latest = _latest(ids, db)
    return [
        {
            "id": chat.id,
            "name": chat.name,
            "member_count": counts.get(chat.id, 0),
            "unread": unread.get(chat.id, 0),
            "notify": member.notify,
            "last_message_at": chat.last_message_at,
            "last_message": _preview(latest.get(chat.id), member, chat, hidden),
        }
        for chat, member in rows
    ]


def _unread(me: User, ids: list[int], hidden: set[int], db: Session) -> dict[int, int]:
    """New messages from people (not me, not anyone blocked, not the chat's own lines)."""
    query = (
        db.query(GroupMessage.chat_id, func.count(GroupMessage.id))
        .join(GroupMember, GroupMember.chat_id == GroupMessage.chat_id)
        .filter(
            GroupMember.user_id == me.id,
            GroupMessage.chat_id.in_(ids),
            GroupMessage.id > GroupMember.last_read_id,
            GroupMessage.sender_id.is_not(None),
            GroupMessage.sender_id.not_in({int(me.id), *hidden}),
            GroupMessage.deleted_at.is_(None),
            GroupMessage.removed_at.is_(None),
        )
        .group_by(GroupMessage.chat_id)
    )
    return {int(chat_id): int(n) for chat_id, n in query}


def _count_members(ids: list[int], db: Session) -> dict[int, int]:
    query = (
        db.query(GroupMember.chat_id, func.count(GroupMember.id))
        .filter(GroupMember.chat_id.in_(ids), GroupMember.status == ACTIVE)
        .group_by(GroupMember.chat_id)
    )
    return {int(chat_id): int(n) for chat_id, n in query}


def _latest(ids: list[int], db: Session) -> dict[int, tuple[GroupMessage, str | None]]:
    newest = (
        db.query(func.max(GroupMessage.id))
        .filter(GroupMessage.chat_id.in_(ids))
        .group_by(GroupMessage.chat_id)
    )
    rows: list[Any] = (
        db.query(GroupMessage, User.username)
        .outerjoin(User, User.id == GroupMessage.sender_id)
        .filter(GroupMessage.id.in_(newest))
        .all()
    )
    return {m.chat_id: (m, name) for m, name in rows}


def _preview(
    latest: tuple[GroupMessage, str | None] | None,
    member: GroupMember,
    chat: GroupChat,
    hidden: set[int],
) -> str | None:
    if latest is None:
        return None
    message, name = latest
    joined_after = all(message.id <= after for c, after, _ in member.history if c == chat.id)
    if joined_after or _state(message, hidden) != "ok":
        return None
    if message.kind == KIND_SYSTEM:
        return message.text
    words = message.text or ("shared a post" if message.kind == KIND_POST else "sent a picture")
    return f"{name}: {words}"[:QUOTE_CHARS]


def _shown(me: User, chat: GroupChat, db: Session) -> tuple[list[GroupMember], set[int], int]:
    """Who is listed with the chat, the posters, and how many people are in it."""
    members = active_members(chat.id, db)
    posters = poster_ids(chat.id, db)
    if is_announce(chat):
        members = [
            m
            for m in members
            if m.role != ROLE_MEMBER or m.user_id in posters or m.user_id == me.id
        ][:STAFF_SHOWN]
        return members, posters, member_count(chat.id, db)
    return members, posters, len(members)


def chat_out(me: User, chat: GroupChat, member: GroupMember, db: Session) -> dict[str, Any]:
    members, posters, count = _shown(me, chat, db)
    users = {int(u.id): u for u in db.query(User).filter(User.id.in_([m.user_id for m in members]))}
    hidden = blocked_either_way(int(me.id), db)
    people = [
        {
            "username": users[m.user_id].username,
            "profile_picture_url": users[m.user_id].profile_picture_url,
            "role": m.role,
            "muted_until": m.muted_until,
            "poster": m.user_id in posters,
            # Receipts are opt-in and mutual: you see others' only while you share yours.
            "read_up_to": m.last_read_id
            if member.show_receipts and m.show_receipts and m.user_id not in hidden
            else None,
        }
        for m in members
        if m.user_id in users
    ]
    return {
        "id": chat.id,
        "name": chat.name,
        "my_username": me.username,
        "my_role": member.role,
        "rules": current_rules(chat, db),
        "rules_version": chat.rules_version,
        "members": people,
        "muted_until": member.muted_until,
        "mute_rule": member.mute_rule,
        "show_receipts": member.show_receipts,
        "notify": member.notify,
        "votes_open_to_members": count > VOTE_MIN_MEMBERS,
        "kind": chat.kind or "group",
        "member_count": count,
        "i_post": int(me.id) in posters,
        "club_post_id": chat.club_post_id,
        "older_messages_waiting": bool(
            chat.revived_after is not None
            and any(after < chat.revived_after for c, after, _ in member.history if c == chat.id)
            and segments(chat, member, db) != [tuple(p) for p in member.history]
        ),
    }
