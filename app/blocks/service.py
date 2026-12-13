"""Blocking: two people who've blocked each other (either way) don't meet.

A block works both ways and everywhere: neither sees the other's posts,
stories or profile posts, neither can follow or message the other, and
neither gets notifications from the other. Blocking also ends any follow
between them and takes each off the other's Top Friends. The blocked person
isn't told; to them it looks like the other account went quiet.
"""

import time
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth.models import User

from .models import Block

MAX_BLOCKS = 10_000


def blocked_either_way(user_id: int, db: Session) -> set[int]:
    """Everyone this user blocked or was blocked by."""
    rows = db.query(Block.blocker_id, Block.blocked_id).filter(
        or_(Block.blocker_id == user_id, Block.blocked_id == user_id)
    )
    return {b if a == user_id else a for a, b in rows}


def is_blocked(a_id: int, b_id: int, db: Session) -> bool:
    return (
        db.query(Block.id)
        .filter(
            or_(
                (Block.blocker_id == a_id) & (Block.blocked_id == b_id),
                (Block.blocker_id == b_id) & (Block.blocked_id == a_id),
            )
        )
        .first()
        is not None
    )


def _drop_from_top_friends(owner: User, other_id: int) -> None:
    ids = owner.top_friend_ids
    if isinstance(ids, list) and other_id in ids:
        owner.top_friend_ids = [i for i in ids if i != other_id]


def block(user: User, target: User, db: Session) -> bool:
    """Block `target`; False if it was already blocked."""
    exists = (
        db.query(Block.id)
        .filter(Block.blocker_id == user.id, Block.blocked_id == target.id)
        .first()
    )
    if exists:
        return False
    db.add(Block(blocker_id=user.id, blocked_id=target.id, created_at=int(time.time())))
    if target in user.followed:
        user.followed.remove(target)
    if user in target.followed:
        target.followed.remove(user)
    _drop_from_top_friends(user, int(target.id))
    _drop_from_top_friends(target, int(user.id))
    db.commit()
    return True


def unblock(user: User, target: User, db: Session) -> bool:
    deleted = (
        db.query(Block)
        .filter(Block.blocker_id == user.id, Block.blocked_id == target.id)
        .delete(synchronize_session=False)
    )
    db.commit()
    return bool(deleted)


def my_blocks(user: User, db: Session) -> list[dict]:
    rows: list[Any] = (
        db.query(User.username, Block.created_at)
        .join(Block, Block.blocked_id == User.id)
        .filter(Block.blocker_id == user.id)
        .order_by(Block.created_at.desc())
        .limit(MAX_BLOCKS)
        .all()
    )
    return [{"username": name, "blocked_at": at} for name, at in rows]


def block_count(user: User, db: Session) -> int:
    return db.query(Block.id).filter(Block.blocker_id == user.id).count()
