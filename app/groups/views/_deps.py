"""The signed-in person, the chat in the path and their place in it."""

from dataclasses import dataclass

from fastapi import Depends
from sqlalchemy.orm import Session

from app.auth.models import User
from app.common.db import get_db
from app.common.deps import required_user
from app.common.utils import require_verified

from ..access import my_chat
from ..models import GroupChat, GroupMember


@dataclass(frozen=True)
class Seat:
    me: User
    chat: GroupChat
    member: GroupMember
    db: Session


def seat(chat_id: int, me: User = Depends(required_user), db: Session = Depends(get_db)) -> Seat:
    """404 unless the person is in this chat (403, with the rule, if they were banned)."""
    chat, member = my_chat(me, chat_id, db)
    return Seat(me, chat, member, db)


def verified_seat(at: Seat = Depends(seat)) -> Seat:
    """For anything other people will see."""
    require_verified(at.me)
    return at
