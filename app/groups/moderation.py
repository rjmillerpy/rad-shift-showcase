"""What a chat's admins can do, and the limits on it (approved 2026-12-13).

Every action cites a rule that applied at the time and goes in a log every
member can read. A removed message leaves a placeholder. Bans end by
themselves unless two admins agree on a permanent one, and an admin who
bans a lot of people in a day is paused until a site moderator looks.
"""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.admin.models import REPORT_STATUS_PENDING, Report, ReportTarget
from app.auth.models import User
from app.notifications.service import give_notice

from .access import (
    live_ban,
    locked_chat,
    log_action,
    member_of,
    need_admin,
    need_owner,
    now,
    outranks,
    say,
    tell_chat,
    until_text,
)
from .constants import (
    ACTIVE,
    BAN_BRAKE,
    BRAKE,
    DAY,
    MESSAGE_NOT_FOUND,
    REMOVED,
    ROLE_ADMIN,
    ROLE_MEMBER,
    ROLE_OWNER,
    SHIELD_SECONDS,
    SITE_DECISION,
)
from .models import GroupAction, GroupBan, GroupChat, GroupMember, GroupMessage
from .rules import cite, last_moment

OUTRANKED = "You can do that only to people below your role"
PERMANENT_HOLD_DAYS = 30


def _target(
    me: User, chat: GroupChat, member: GroupMember, username: str, db: Session
) -> tuple[User, GroupMember]:
    """Someone in the chat (now or before) whom this admin outranks."""
    need_admin(member)
    them = db.query(User).filter_by(username=username).first()
    theirs = member_of(chat.id, int(them.id), db) if them is not None else None
    if them is None or theirs is None:
        raise HTTPException(status_code=404, detail="They're not in this chat")
    if them.id == me.id or not outranks(member, theirs):
        raise HTTPException(status_code=403, detail=OUTRANKED)
    return them, theirs


# ── Messages ─────────────────────────────────────────────────────────


def _message(chat: GroupChat, message_id: int, db: Session) -> GroupMessage:
    message = db.query(GroupMessage).filter_by(id=message_id, chat_id=chat.id).first()
    if message is None or message.sender_id is None:
        raise HTTPException(status_code=404, detail=MESSAGE_NOT_FOUND)
    return message


def remove_message(
    me: User, chat: GroupChat, member: GroupMember, message_id: int, rule: str, db: Session
) -> None:
    need_admin(member)
    message = _message(chat, message_id, db)
    sender_id = message.sender_id or 0
    if sender_id != me.id and not outranks(member, member_of(chat.id, sender_id, db)):
        raise HTTPException(status_code=403, detail=OUTRANKED)
    if message.removed_at is not None:
        return
    words = cite(chat, rule, message.id, db)
    message.removed_at, message.removed_rule = now(), words
    log_action(
        chat.id, int(me.id), "remove_message", db,
        target_user_id=sender_id, message_id=message.id, rule=words,
    )  # fmt: skip
    if sender_id != me.id:
        give_notice(db, sender_id, "chat_action", chat.id)
    tell_chat(chat.id, db)
    db.commit()


def restore_message(
    me: User, chat: GroupChat, member: GroupMember, message_id: int, db: Session
) -> None:
    need_admin(member)
    message = _message(chat, message_id, db)
    if message.removed_at is None:
        return
    if message.removed_by_site:
        raise HTTPException(status_code=403, detail=SITE_DECISION)
    message.removed_at = message.removed_rule = None
    log_action(
        chat.id, int(me.id), "restore_message", db,
        target_user_id=message.sender_id, message_id=message.id,
    )  # fmt: skip
    tell_chat(chat.id, db)
    db.commit()


# ── Mutes ────────────────────────────────────────────────────────────


def mute(
    me: User, chat: GroupChat, member: GroupMember, username: str, hours: int, rule: str, db: Session
) -> None:  # fmt: skip
    them, theirs = _target(me, chat, member, username, db)
    words = cite(chat, rule, last_moment(chat.id, int(them.id), theirs, db), db)
    theirs.muted_until, theirs.mute_rule = now() + hours * 3600, words
    log_action(
        chat.id, int(me.id), "mute", db,
        target_user_id=them.id, rule=words, detail=until_text(theirs.muted_until),
    )  # fmt: skip
    give_notice(db, int(them.id), "chat_action", chat.id)
    tell_chat(chat.id, db)
    db.commit()


def unmute(me: User, chat: GroupChat, member: GroupMember, username: str, db: Session) -> None:
    them, theirs = _target(me, chat, member, username, db)
    if theirs.muted_until is None:
        return
    theirs.muted_until = theirs.mute_rule = None
    log_action(chat.id, int(me.id), "unmute", db, target_user_id=them.id)
    tell_chat(chat.id, db)
    db.commit()


# ── Removals and bans ────────────────────────────────────────────────


def _check_brake(chat: GroupChat, member: GroupMember, db: Session) -> None:
    """Too many bans in a day: stop, and ask a site moderator to look."""
    if not member.bans_paused:
        # Once a site moderator has looked and given the power back, count afresh.
        resumed = (
            db.query(func.max(GroupAction.id))
            .filter_by(chat_id=chat.id, action="resume_bans", target_user_id=member.user_id)
            .scalar()
        )
        today = (
            db.query(GroupAction.id)
            .filter(
                GroupAction.chat_id == chat.id,
                GroupAction.actor_id == member.user_id,
                GroupAction.action.in_(("ban", "remove_member")),
                GroupAction.created_at > now() - DAY,
                GroupAction.id > (resumed or 0),
            )
            .count()
        )
        if today < BAN_BRAKE:
            return
        member.bans_paused = True
        say(chat, "An admin's ban power is paused: they removed many people in one day.", db)
        log_action(chat.id, None, "pause_bans", db, target_user_id=member.user_id)
        db.add(
            Report(
                reporter_user_id=None,  # raised by the brake, not a person
                target_type=ReportTarget.CHAT_BANS.value,
                group_chat_id=chat.id,
                reported_user_id=member.user_id,
                reason=f"{today} bans and removals in {chat.name} within a day",
                evidence=_ban_list(chat, member.user_id, db),
                status=REPORT_STATUS_PENDING,
                unix_timestamp=now(),
            )
        )
        tell_chat(chat.id, db)
        db.commit()
    raise HTTPException(status_code=429, detail=BRAKE)


def _ban_list(chat: GroupChat, actor_id: int, db: Session) -> str:
    rows: Any = (
        db.query(GroupAction, User.username)
        .outerjoin(User, User.id == GroupAction.target_user_id)
        .filter(GroupAction.chat_id == chat.id, GroupAction.actor_id == actor_id)
        .order_by(GroupAction.id.desc())
        .limit(40)
    )
    return "\n".join(f"{a.action} {name}: {a.rule or ''} {a.detail or ''}" for a, name in rows)


def ban(
    me: User,
    chat: GroupChat,
    member: GroupMember,
    username: str,
    days: int,
    permanent: bool,
    rule: str,
    db: Session,
) -> None:
    """Remove someone: 0 days (they can come back), 1, 7 or 30, or ask for permanent."""
    them, theirs = _target(me, chat, member, username, db)
    locked_chat(chat.id, db)
    _check_brake(chat, member, db)
    if days == 0 and not permanent and theirs.status != ACTIVE:
        raise HTTPException(status_code=404, detail="They're not in this chat")
    if live_ban(chat.id, int(them.id), db) is not None:
        raise HTTPException(status_code=400, detail="They're already banned")
    _respect_members_vote(chat, int(them.id), db)
    words = cite(chat, rule, last_moment(chat.id, int(them.id), theirs, db), db)
    days = PERMANENT_HOLD_DAYS if permanent else days
    until = now() + days * DAY
    if days:
        db.add(
            GroupBan(
                chat_id=chat.id, user_id=them.id, banned_by=me.id, rule=words, created_at=now(),
                expires_at=until, permanent_asked=permanent,
            )
        )  # fmt: skip
    theirs.status, theirs.role = REMOVED, ROLE_MEMBER
    detail = until_text(until) if days else "can come back with an invite"
    log_action(
        chat.id, int(me.id), "ban" if days else "remove_member", db, target_user_id=them.id,
        rule=words, detail=f"{detail}; permanent if another admin agrees" if permanent else detail,
    )  # fmt: skip
    give_notice(db, int(them.id), "chat_action", chat.id)
    db.flush()
    tell_chat(chat.id, db, also=[int(them.id)])
    db.commit()


def _respect_members_vote(chat: GroupChat, user_id: int, db: Session) -> None:
    overruled = (
        db.query(GroupBan.id)
        .filter(
            GroupBan.chat_id == chat.id,
            GroupBan.user_id == user_id,
            GroupBan.lifted_how == "vote",
            GroupBan.lifted_at > now() - SHIELD_SECONDS,
        )
        .first()
    )
    if overruled is not None:
        raise HTTPException(
            status_code=409, detail="The members voted to undo their last ban: wait a week"
        )


def _open_ban(chat: GroupChat, ban_id: int, db: Session) -> GroupBan:
    row = db.query(GroupBan).filter_by(id=ban_id, chat_id=chat.id, lifted_at=None).first()
    if row is None or (row.expires_at is not None and row.expires_at <= now()):
        raise HTTPException(status_code=404, detail="That ban is over")
    return row


def confirm_permanent(
    me: User, chat: GroupChat, member: GroupMember, ban_id: int, db: Session
) -> None:
    need_admin(member)
    row = _open_ban(chat, ban_id, db)
    if not row.permanent_asked or row.expires_at is None:
        raise HTTPException(status_code=400, detail="Nobody asked for this ban to be permanent")
    if row.banned_by == me.id:
        raise HTTPException(status_code=403, detail="A different admin has to agree")
    row.expires_at, row.confirmed_by = None, int(me.id)
    log_action(
        chat.id, int(me.id), "confirm_permanent_ban", db, target_user_id=row.user_id, rule=row.rule
    )
    give_notice(db, row.user_id, "chat_action", chat.id)
    tell_chat(chat.id, db)
    db.commit()


def lift_ban(me: User, chat: GroupChat, member: GroupMember, ban_id: int, db: Session) -> None:
    need_admin(member)
    row = _open_ban(chat, ban_id, db)
    if row.by_site:
        raise HTTPException(status_code=403, detail=SITE_DECISION)
    row.lifted_at, row.lifted_how = now(), "admin"
    log_action(chat.id, int(me.id), "unban", db, target_user_id=row.user_id)
    give_notice(db, row.user_id, "chat_action", chat.id)
    tell_chat(chat.id, db)
    db.commit()


def bans(chat: GroupChat, db: Session) -> list[dict]:
    """Who is banned, until when and for which rule. Every member can see it."""
    rows: list[Any] = (
        db.query(GroupBan, User.username)
        .join(User, User.id == GroupBan.user_id)
        .filter(GroupBan.chat_id == chat.id, GroupBan.lifted_at.is_(None))
        .order_by(GroupBan.id.desc())
        .limit(200)
        .all()
    )
    return [
        {"id": b.id, "username": name, "rule": b.rule, "expires_at": b.expires_at,
         "awaiting_second_admin": b.permanent_asked and b.expires_at is not None}
        for b, name in rows
        if b.expires_at is None or b.expires_at > now()
    ]  # fmt: skip


# ── Roles and the log ────────────────────────────────────────────────


def set_role(
    me: User, chat: GroupChat, member: GroupMember, username: str, role: str, db: Session
) -> None:
    need_owner(member)
    them, theirs = _target(me, chat, member, username, db)
    if theirs.status != ACTIVE:
        raise HTTPException(status_code=404, detail="They're not in this chat")
    if role != ROLE_MEMBER and (theirs.no_admin_until or 0) > now():
        raise HTTPException(
            status_code=409,
            detail=f"The members voted them out as admin: not {until_text(theirs.no_admin_until)}",
        )
    if role == theirs.role:
        return
    theirs.role = role
    if role == ROLE_OWNER:
        member.role = ROLE_ADMIN
    words = {ROLE_OWNER: "the owner", ROLE_ADMIN: "an admin", ROLE_MEMBER: "no longer an admin"}
    say(chat, f"{them.username} is now {words[role]}".replace("now no", "no"), db)
    log_action(chat.id, int(me.id), f"make_{role}", db, target_user_id=them.id)
    tell_chat(chat.id, db)
    db.commit()


def mod_log(chat: GroupChat, before: int | None, db: Session) -> list[dict]:
    query = db.query(GroupAction).filter(GroupAction.chat_id == chat.id)
    if before is not None:
        query = query.filter(GroupAction.id < before)
    rows = query.order_by(GroupAction.id.desc()).limit(50).all()
    ids = {i for a in rows for i in (a.actor_id, a.target_user_id) if i is not None}
    named: Any = db.query(User.id, User.username).filter(User.id.in_(ids))
    names = {int(i): n for i, n in named}
    return [
        {
            "id": a.id,
            "action": a.action,
            "actor": names.get(a.actor_id or 0),
            "target": names.get(a.target_user_id or 0),
            "message_id": a.message_id,
            "rule": a.rule,
            "detail": a.detail,
            "created_at": a.created_at,
        }
        for a in rows
    ]
