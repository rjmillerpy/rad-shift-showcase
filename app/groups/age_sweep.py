"""Hourly, with the janitor: keep under-18s and adults apart in chats that drifted (see ages.py).

Someone who joined young leaves once they turn 20. A chat that still mixes ages
after that (only possible from before the rule) loses its under-18s instead.
Both leave quietly, as if they had left themselves: telling the chat why would
tell it their age.
"""

import logging
from datetime import timedelta

from sqlalchemy.orm import Session

from app.auth.age import ADULT_AGE, today
from app.auth.models import User

from .access import locked_chat, tell_chat
from .ages import is_minor, joined_young, may_stay_with_minors, members_with_users
from .chats import end_quietly, hand_over
from .constants import ACTIVE, LEFT, ROLE_MEMBER, ROLE_OWNER
from .models import GroupChat, GroupMember

logger = logging.getLogger(__name__)


def _chats_with_minors(db: Session) -> list[int]:
    born_after = today() - timedelta(days=366 * ADULT_AGE)  # a little wide; is_minor decides
    rows = (
        db.query(GroupMember.chat_id, User)
        .join(User, User.id == GroupMember.user_id)
        .join(GroupChat, GroupChat.id == GroupMember.chat_id)
        .filter(
            GroupMember.status == ACTIVE,
            GroupChat.ended_at.is_(None),
            User.birthdate > born_after,  # type: ignore[arg-type]  # an untyped Column
        )
        .all()
    )
    return sorted({chat_id for chat_id, user in rows if is_minor(user)})


def _out(chat: GroupChat, member: GroupMember, db: Session) -> None:
    if member.role == ROLE_OWNER and hand_over(chat, member, db) is None:
        end_quietly(chat)
    member.status, member.role = LEFT, ROLE_MEMBER
    db.flush()
    tell_chat(chat.id, db, also=[member.user_id])
    logger.info("group %s: user %s left to keep ages apart", chat.id, member.user_id)


def keep_ages_apart(db: Session) -> int:
    """Returns how many people left (each chat commits on its own)."""
    gone = 0
    for chat_id in _chats_with_minors(db):
        chat = locked_chat(chat_id, db)
        aged_out = [
            m
            for m, u in members_with_users(chat_id, db)
            if not is_minor(u)
            and joined_young(u, m.joined_at)
            and not may_stay_with_minors(u, m.joined_at)
        ]
        for member in aged_out:
            _out(chat, member, db)
        people = members_with_users(chat_id, db)
        if any(not is_minor(u) and not may_stay_with_minors(u, m.joined_at) for m, u in people):
            minors = [m for m, u in people if is_minor(u)]
            for member in minors:
                _out(chat, member, db)
            gone += len(minors)
        gone += len(aged_out)
        db.commit()
    return gone
