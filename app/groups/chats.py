"""Starting, leaving, ending, reviving and forking a chat."""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.models import User

from .access import (
    Segment,
    active_members,
    check_room,
    forked_history,
    latest_message_id,
    locked_chat,
    log_action,
    member_of,
    need_admin,
    need_owner,
    now,
    say,
    segments,
    tell_chat,
)
from .announce import add_first_poster
from .constants import (
    ACTIVE,
    DAY,
    ENDED_BY_MODERATORS,
    ENDED_BY_OWNER,
    ENDED_EMPTY,
    FORK,
    KEEP_SECONDS,
    KIND_ANNOUNCE,
    LEFT,
    MAX_CHATS,
    MAX_NAME,
    NEW_CHATS_PER_DAY,
    NOT_FOUND,
    REVIVE,
    ROLE_ADMIN,
    ROLE_MEMBER,
    ROLE_OWNER,
)
from .invites import invite_people
from .models import GroupChat, GroupMember
from .rules import current_rules, save_rules


def clean_name(name: str) -> str:
    cleaned = " ".join(name.split())
    if not cleaned or len(cleaned) > MAX_NAME:
        raise HTTPException(status_code=400, detail=f"A name of 1 to {MAX_NAME} characters")
    return cleaned


def _new_chat(me: User, name: str, rules: list[str], db: Session, **fields: Any) -> GroupChat:
    check_room(me, db)
    made = (
        db.query(func.count(GroupChat.id))
        .filter(GroupChat.created_by == me.id, GroupChat.created_at > now() - DAY)
        .scalar()
    )
    if made >= NEW_CHATS_PER_DAY:
        raise HTTPException(
            status_code=429, detail=f"You can start {NEW_CHATS_PER_DAY} chats a day"
        )
    chat = GroupChat(
        name=clean_name(name), created_by=me.id, created_at=now(), rules_version=1, **fields
    )
    db.add(chat)
    db.flush()
    save_rules(chat, rules, db, version=1)
    return chat


def _seat_owner(me: User, chat: GroupChat, history: list[Segment], db: Session) -> None:
    db.add(
        GroupMember(
            chat_id=chat.id,
            user_id=me.id,
            role=ROLE_OWNER,
            status=ACTIVE,
            joined_at=now(),
            history=[list(part) for part in history],
        )
    )
    db.flush()


def create_chat(
    me: User, name: str, rules: list[str], usernames: list[str], db: Session,
    announce: bool = False, **fields: int,
) -> GroupChat:  # fmt: skip
    """A new chat with me as owner. fields: extra GroupChat columns (club_post_id)."""
    chat = _new_chat(me, name, rules, db, **fields)
    if announce:
        chat.kind = KIND_ANNOUNCE
        add_first_poster(chat, int(me.id), db)
    _seat_owner(me, chat, [(chat.id, 0, None)], db)
    say(chat, f"{me.username} started the chat", db)
    invite_people(me, chat, usernames, db)
    tell_chat(chat.id, db)
    db.commit()
    return chat


def rename(me: User, chat: GroupChat, member: GroupMember, name: str, db: Session) -> None:
    need_admin(member)
    chat.name = clean_name(name)
    say(chat, f"{me.username} renamed the chat to {chat.name}", db)
    log_action(chat.id, int(me.id), "rename", db, detail=chat.name)
    tell_chat(chat.id, db)
    db.commit()


def _end(chat: GroupChat, how: str) -> None:
    chat.ended_at, chat.ended_by = now(), how


def end_quietly(chat: GroupChat) -> None:
    """The last one has gone: still on their list, so they can revive it (the caller commits)."""
    _end(chat, ENDED_EMPTY)


def end_chat(me: User, chat: GroupChat, member: GroupMember, db: Session) -> None:
    need_owner(member)
    _end(chat, ENDED_BY_OWNER)
    tell_chat(chat.id, db)
    db.commit()


def close_by_moderators(chat: GroupChat, db: Session) -> None:
    """A site moderator shut it down: nobody can revive it (the caller logs and commits)."""
    _end(chat, ENDED_BY_MODERATORS)
    tell_chat(chat.id, db)


def hand_over(chat: GroupChat, leaving: GroupMember, db: Session) -> GroupMember | None:
    """The longest-serving admin becomes owner, or failing that the longest-serving member."""
    rest = [m for m in active_members(chat.id, db) if m.user_id != leaving.user_id]
    heir = next((m for m in rest if m.role == ROLE_ADMIN), rest[0] if rest else None)
    if heir is not None:
        heir.role = ROLE_OWNER
        heir_user = db.get(User, heir.user_id)
        say(chat, f"{heir_user.username if heir_user else 'Someone'} is now the owner", db)
        log_action(chat.id, None, "new_owner", db, target_user_id=heir.user_id)
    return heir


def leave(me: User, chat: GroupChat, member: GroupMember, db: Session) -> None:
    """Quietly: no announcement. The last one out ends the chat."""
    locked_chat(chat.id, db)
    if member.role == ROLE_OWNER and hand_over(chat, member, db) is None:
        _end(chat, ENDED_EMPTY)  # still on the list, so they can revive it
    else:
        member.status, member.role = LEFT, ROLE_MEMBER
    db.flush()
    tell_chat(chat.id, db, also=[int(me.id)])
    db.commit()


def ended_chats(me: User, db: Session) -> list[dict]:
    """Chats I was in when they ended, while they can still be revived."""
    rows = (
        db.query(GroupChat)
        .join(GroupMember, GroupMember.chat_id == GroupChat.id)
        .filter(
            GroupMember.user_id == me.id,
            GroupMember.status == ACTIVE,
            GroupChat.ended_at > now() - KEEP_SECONDS,
            GroupChat.ended_by != ENDED_BY_MODERATORS,
        )
        .order_by(GroupChat.ended_at.desc())
        .limit(MAX_CHATS)
        .all()
    )
    return [
        {"id": c.id, "name": c.name, "ended_at": c.ended_at, "gone_at": c.ended_at + KEEP_SECONDS}
        for c in rows
        if c.ended_at is not None
    ]


def revive(me: User, chat_id: int, db: Session) -> GroupChat:
    """Bring an ended chat back, with only those who say yes.

    The one who revives it becomes owner; everyone else who was there gets an
    invite. Old messages show again once everyone who has returned agrees.
    """
    chat = locked_chat(chat_id, db)
    member = member_of(chat_id, int(me.id), db)
    revivable = (
        chat.ended_at is not None
        and chat.ended_at > now() - KEEP_SECONDS
        and chat.ended_by != ENDED_BY_MODERATORS
    )
    if not revivable or member is None or member.status != ACTIVE:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    check_room(me, db)
    everyone = active_members(chat_id, db)
    for other in everyone:
        # If someone refused last time, what was hidden then stays hidden.
        other.history = [list(part) for part in segments(chat, other, db)]
    for other in everyone:
        other.status, other.role, other.shares_history = LEFT, ROLE_MEMBER, None
        other.muted_until = None
    member.status, member.role, member.shares_history = ACTIVE, ROLE_OWNER, True
    chat.ended_at = chat.ended_by = None
    chat.revived_after = latest_message_id(chat_id, db)
    db.flush()
    say(chat, f"{me.username} revived the chat", db)
    _invite_back(me, chat, [m for m in everyone if m.user_id != me.id], REVIVE, db)
    tell_chat(chat.id, db)
    db.commit()
    return chat


def _invite_back(
    me: User, chat: GroupChat, members: list[GroupMember], kind: str, db: Session
) -> None:
    ids = [m.user_id for m in members]
    rows: Any = db.query(User.username).filter(User.id.in_(ids))
    names = [str(name) for (name,) in rows]
    invite_people(me, chat, names, db, kind=kind)


def fork(
    me: User, chat: GroupChat, member: GroupMember, name: str, include_admins: bool, db: Session
) -> GroupChat:
    """A new chat with the same rules and history, for everyone who'd rather go there.

    The ability to leave together is what keeps a chat's admins honest.
    """
    point = latest_message_id(chat.id, db)
    rules = [r["text"] for r in current_rules(chat, db)]
    new = _new_chat(me, name, rules, db, forked_from=chat.id, fork_point=point)
    _seat_owner(me, new, forked_history(chat, member, new, db), db)
    say(new, f"{me.username} started this chat from {chat.name}", db)
    others = [
        m
        for m in active_members(chat.id, db)
        if m.user_id != me.id and (include_admins or m.role == ROLE_MEMBER)
    ]
    _invite_back(me, new, others, FORK, db)
    tell_chat(new.id, db)
    db.commit()
    return new
