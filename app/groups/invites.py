"""Getting into a chat: by name (you have to accept) or by link. Nobody is ever just added.

Two people who've blocked each other are never invited back together, and
under-18s hear only from people they follow, as in DMs.
"""

import secrets
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.auth.models import User, followers
from app.blocks.models import Block
from app.blocks.service import blocked_either_way
from app.follow.service import is_following
from app.notifications.service import notify
from app.realtime.bus import publish

from .access import (
    active_ids,
    check_room,
    forked_history,
    latest_message_id,
    live_ban,
    locked_chat,
    member_count,
    member_limit,
    member_of,
    now,
    tell_chat,
)
from .ages import ages_clash, is_minor
from .constants import (
    ACCEPTED,
    ACTIVE,
    AGES_APART,
    CHAT_FULL,
    DAY,
    DECLINED,
    FORK,
    INVITE,
    INVITE_GONE,
    INVITES_PER_DAY,
    KIND_ANNOUNCE,
    LINK_DAYS,
    MAX_INVITED_AT_ONCE,
    MAX_LINK_USES,
    MAX_LINKS,
    MINOR_NEEDS_FRIEND,
    PENDING,
    REVIVE,
    ROLE_MEMBER,
    RULES_CHANGED,
)
from .models import GroupChat, GroupInvitation, GroupLink, GroupMember
from .rules import current_rules


def _may_invite(
    me: User, them: User, chat: GroupChat, inside: set[int], db: Session, kind: str = INVITE
) -> bool:
    if them.id == me.id or them.is_hidden or int(them.id) in inside:
        return False
    if blocked_either_way(int(them.id), db) & (inside | {int(me.id)}):
        return False
    if is_minor(them) and not is_following(int(them.id), int(me.id), db):
        return False
    was = member_of(chat.id, int(them.id), db) if kind == REVIVE else None
    if ages_clash(them, chat.id, db, was.joined_at if was is not None else None):
        return False  # left out quietly, like the rest: saying why would tell their age
    return live_ban(chat.id, int(them.id), db) is None


def invite_people(
    me: User, chat: GroupChat, usernames: list[str], db: Session, kind: str = INVITE
) -> list[str]:
    """Invite who may be invited; returns the names that were (the caller commits).

    The rest are left out without saying why: the reason could be a block.
    """
    names = list(dict.fromkeys(usernames))
    if kind == INVITE and len(names) > MAX_INVITED_AT_ONCE:
        raise HTTPException(
            status_code=400, detail=f"Invite up to {MAX_INVITED_AT_ONCE} people at once"
        )
    sent_today = (
        db.query(GroupInvitation.id)
        .filter(
            GroupInvitation.invited_by == me.id,
            GroupInvitation.created_at > now() - DAY,
            GroupInvitation.kind == INVITE,
        )
        .count()
    )
    if kind == INVITE and sent_today + len(names) > INVITES_PER_DAY:
        raise HTTPException(status_code=429, detail=f"{INVITES_PER_DAY} invites a day at most")
    people = db.query(User).filter(User.username.in_(names)).all() if names else []
    inside = set(active_ids(chat.id, db))
    invited = []
    for them in people:
        if _may_invite(me, them, chat, inside, db, kind) and _ask(me, them, chat, kind, db):
            invited.append(str(them.username))
    return sorted(invited)


def _ask(me: User, them: User, chat: GroupChat, kind: str, db: Session) -> bool:
    row = db.query(GroupInvitation).filter_by(chat_id=chat.id, user_id=them.id).first()
    if row is not None and row.status == PENDING:
        return True
    if row is not None and row.status == DECLINED and kind == INVITE:
        said_no_lately = row.created_at > now() - 30 * DAY
        if said_no_lately:  # it means no for a month, and the inviter isn't told
            return True
    if row is None:
        row = GroupInvitation(chat_id=chat.id, user_id=them.id)
        db.add(row)
    row.invited_by, row.kind = int(me.id), kind
    row.status, row.created_at = PENDING, now()
    notify(db, int(them.id), me, "chat_invite", group_chat_id=chat.id)
    publish(db, [int(them.id)], {"type": "group", "chat_id": chat.id})
    return True


def my_invitations(me: User, db: Session) -> list[dict]:
    rows: list[Any] = (
        db.query(GroupInvitation, GroupChat, User.username)
        .join(GroupChat, GroupChat.id == GroupInvitation.chat_id)
        .join(User, User.id == GroupInvitation.invited_by)
        .filter(
            GroupInvitation.user_id == me.id,
            GroupInvitation.status == PENDING,
            GroupChat.ended_at.is_(None),
        )
        .order_by(GroupInvitation.id.desc())
        .limit(100)
        .all()
    )
    hidden = blocked_either_way(int(me.id), db)
    return [
        {"id": inv.id, "kind": inv.kind, "invited_by": name, **preview(me, chat, db)}
        for inv, chat, name in rows
        if inv.invited_by not in hidden
    ]


def preview(me: User, chat: GroupChat, db: Session) -> dict:
    """What you see before joining: the name, how many people, the rules."""
    i_blocked = (
        db.query(Block.id)
        .join(GroupMember, GroupMember.user_id == Block.blocked_id)
        .filter(
            Block.blocker_id == me.id,
            GroupMember.chat_id == chat.id,
            GroupMember.status == ACTIVE,
        )
        .first()
    )
    member = member_of(chat.id, int(me.id), db)
    return {
        "chat_id": chat.id,
        "name": chat.name,
        "member_count": member_count(chat.id, db),
        "rules": current_rules(chat, db),
        "rules_version": chat.rules_version,
        # Only people I blocked: being blocked is never revealed.
        "has_someone_i_blocked": i_blocked is not None,
        "already_in": member is not None and member.status == ACTIVE,
    }


def _my_invitation(me: User, invitation_id: int, db: Session) -> GroupInvitation:
    row = (
        db.query(GroupInvitation).filter_by(id=invitation_id, user_id=me.id, status=PENDING).first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail=INVITE_GONE)
    return row


def accept(
    me: User, invitation_id: int, rules_version: int, share_history: bool, db: Session
) -> GroupChat:
    row = _my_invitation(me, invitation_id, db)
    chat = locked_chat(row.chat_id, db)
    if row.kind != INVITE and blocked_either_way(int(me.id), db) & set(active_ids(chat.id, db)):
        raise HTTPException(status_code=404, detail=INVITE_GONE)
    _seat(me, chat, rules_version, db, kind=row.kind, share_history=share_history)
    row.status = ACCEPTED
    tell_chat(chat.id, db)
    db.commit()
    return chat


def decline(me: User, invitation_id: int, db: Session) -> None:
    """Nobody is told."""
    _my_invitation(me, invitation_id, db).status = DECLINED
    db.commit()


def _seat(
    me: User,
    chat: GroupChat,
    rules_version: int,
    db: Session,
    kind: str = INVITE,
    share_history: bool = False,
) -> None:
    """Put someone in the chat, having checked everything that could stop it."""
    if chat.ended_at is not None or live_ban(chat.id, int(me.id), db) is not None:
        raise HTTPException(status_code=404, detail=INVITE_GONE)
    member = member_of(chat.id, int(me.id), db)
    if member is not None and member.status == ACTIVE:
        return
    if rules_version != chat.rules_version:
        raise HTTPException(status_code=409, detail=RULES_CHANGED)
    returning = member.joined_at if member is not None and kind == REVIVE else None
    if ages_clash(me, chat.id, db, returning):
        raise HTTPException(status_code=403, detail=AGES_APART)
    if member_count(chat.id, db) >= member_limit(chat):
        raise HTTPException(status_code=400, detail=CHAT_FULL)
    check_room(me, db)
    here = latest_message_id(chat.id, db)
    fresh: list = [[chat.id, here, None]]
    if member is None:
        member = GroupMember(chat_id=chat.id, user_id=me.id, history=fresh)
        if chat.kind == KIND_ANNOUNCE:
            member.notify = "none"  # members choose mentions or all posts themselves
        db.add(member)
        member.history = _history_from_old_chat(me, chat, db) if kind == FORK else fresh
    elif kind == REVIVE:
        member.shares_history = share_history
    else:  # came back after leaving: they see from now on, like anyone new
        member.history, member.shares_history = fresh, None
    member.role, member.status = ROLE_MEMBER, ACTIVE
    if returning is None:  # back after a revival: still the day they first joined
        member.joined_at = now()
    member.last_read_id = here
    db.flush()


def _history_from_old_chat(me: User, chat: GroupChat, db: Session) -> list:
    old = db.get(GroupChat, chat.forked_from) if chat.forked_from else None
    was = member_of(old.id, int(me.id), db) if old is not None else None
    if old is None or was is None:
        return [[chat.id, 0, None]]
    return [list(part) for part in forked_history(old, was, chat, db)]


# ── Links ────────────────────────────────────────────────────────────


def _live_links(chat: GroupChat, db: Session) -> list[GroupLink]:
    rows = (
        db.query(GroupLink)
        .filter(
            GroupLink.chat_id == chat.id,
            GroupLink.revoked_at.is_(None),
            GroupLink.expires_at > now(),
            GroupLink.uses < GroupLink.max_uses,
        )
        .order_by(GroupLink.id.desc())
    )
    return rows.all()


def links(chat: GroupChat, db: Session) -> list[dict]:
    return [
        {"id": x.id, "token": x.token, "expires_at": x.expires_at, "max_uses": x.max_uses,
         "uses": x.uses}
        for x in _live_links(chat, db)
    ]  # fmt: skip


def make_link(me: User, chat: GroupChat, max_uses: int, db: Session) -> None:
    if len(_live_links(chat, db)) >= MAX_LINKS:
        raise HTTPException(status_code=400, detail=f"Up to {MAX_LINKS} links: turn one off first")
    db.add(
        GroupLink(
            chat_id=chat.id,
            token=secrets.token_urlsafe(24),
            created_by=me.id,
            created_at=now(),
            expires_at=now() + LINK_DAYS * DAY,
            max_uses=min(max_uses, MAX_LINK_USES),
        )
    )
    db.commit()


def revoke_link(chat: GroupChat, link_id: int, db: Session) -> None:
    link = db.query(GroupLink).filter_by(id=link_id, chat_id=chat.id).first()
    if link is None:
        raise HTTPException(status_code=404, detail="Link not found")
    link.revoked_at = now()
    db.commit()


def _chat_by_token(token: str, db: Session) -> tuple[GroupLink, GroupChat]:
    link = db.query(GroupLink).filter_by(token=token).first()
    chat = db.get(GroupChat, link.chat_id) if link is not None else None
    if (
        link is None
        or chat is None
        or chat.ended_at is not None
        or link not in _live_links(chat, db)
    ):
        raise HTTPException(status_code=404, detail=INVITE_GONE)
    return link, chat


def link_preview(me: User, token: str, db: Session) -> dict:
    _, chat = _chat_by_token(token, db)
    if live_ban(chat.id, int(me.id), db) is not None:
        raise HTTPException(status_code=404, detail=INVITE_GONE)
    return preview(me, chat, db)


def join_by_link(me: User, token: str, rules_version: int, db: Session) -> GroupChat:
    link, chat = _chat_by_token(token, db)
    locked_chat(chat.id, db)
    db.refresh(link)
    if link.uses >= link.max_uses:
        raise HTTPException(status_code=404, detail=INVITE_GONE)
    inside = active_ids(chat.id, db)
    if is_minor(me) and not _follows_any(me, inside, db):
        raise HTTPException(status_code=403, detail=MINOR_NEEDS_FRIEND)
    if int(me.id) in inside:
        return chat
    _seat(me, chat, rules_version, db)
    link.uses += 1
    tell_chat(chat.id, db)
    db.commit()
    return chat


def _follows_any(me: User, user_ids: list[int], db: Session) -> bool:
    return (
        db.query(followers.c.followed_id)
        .filter(followers.c.follower_id == me.id, followers.c.followed_id.in_(user_ids))
        .first()
        is not None
    )
