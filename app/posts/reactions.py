"""Reactions that say something (Thinking-first design, Phase 1).

One per person per post, picked from a short fixed set, with an optional
note everyone can see. Sending again changes it; taking it back removes it.
They replace like-centred rewards: nothing here keeps score of a person.
"""

import time
from typing import Literal, get_args

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.models import User
from app.blocks.service import is_blocked
from app.engagement.producer import emit
from app.engagement.schema import PostEventType
from app.notifications.service import notify

from .models import PostModel, PostReaction

ReactionKind = Literal["helpful", "good_sources", "fair_point", "made_me_think", "same_question"]
REACTION_KINDS: tuple[str, ...] = get_args(ReactionKind)
MAX_NOTE_LENGTH = 140
LIST_LIMIT = 50


def _post_to_react_to(post_id: int, user: User, db: Session) -> PostModel:
    post = db.query(PostModel).filter(PostModel.id == post_id).first()
    if post is None or post.is_draft:
        raise HTTPException(status_code=404, detail="Post not found")
    if post.user_id == user.id:
        raise HTTPException(status_code=400, detail="You can't react to your own post")
    if is_blocked(int(user.id), int(post.user_id), db) or is_blocked(
        int(post.user_id), int(user.id), db
    ):
        raise HTTPException(status_code=404, detail="Post not found")
    return post


def counts(post_id: int, db: Session) -> dict[str, int]:
    rows = (
        db.query(PostReaction.kind, func.count(PostReaction.id))
        .filter(PostReaction.post_id == post_id)
        .group_by(PostReaction.kind)
        .all()
    )
    return {str(kind): int(n) for kind, n in rows if kind in REACTION_KINDS}


def react(post_id: int, kind: str, note: str | None, user: User, db: Session) -> dict:
    post = _post_to_react_to(post_id, user, db)
    note = (note or "").strip() or None
    existing = db.query(PostReaction).filter_by(user_id=user.id, post_id=post_id).first()
    if existing is None:
        db.add(PostReaction(user_id=user.id, post_id=post_id, kind=kind, note=note))
        notify(db, int(post.user_id), user, "reaction", post_id)
    else:
        existing.kind = kind
        existing.note = note
        existing.created_at = int(time.time())
    db.commit()
    if existing is None:
        emit(PostEventType.REACTED, post_id, int(user.id))
    return {"reactions": counts(post_id, db), "mine": kind}


def take_back(post_id: int, user: User, db: Session) -> dict:
    removed = db.query(PostReaction).filter_by(user_id=user.id, post_id=post_id).delete()
    db.commit()
    if removed:
        emit(PostEventType.UNREACTED, post_id, int(user.id))
    return {"reactions": counts(post_id, db), "mine": None}


def batch_counts(post_ids: list[int], db: Session) -> dict[int, dict[str, int]]:
    """Each post's reactions by kind, for a whole page in one query."""
    out: dict[int, dict[str, int]] = {}
    if not post_ids:
        return out
    rows = (
        db.query(PostReaction.post_id, PostReaction.kind, func.count(PostReaction.id))
        .filter(PostReaction.post_id.in_(post_ids))
        .group_by(PostReaction.post_id, PostReaction.kind)
        .all()
    )
    for post_id, kind, n in rows:
        if kind in REACTION_KINDS:
            out.setdefault(post_id, {})[kind] = n
    return out


def batch_mine(post_ids: list[int], user: User | None, db: Session) -> dict[int, str]:
    """The viewer's own reaction on each post of a page."""
    if user is None or not post_ids:
        return {}
    return dict(
        db.query(PostReaction.post_id, PostReaction.kind)
        .filter(PostReaction.user_id == user.id, PostReaction.post_id.in_(post_ids))
        .all()
    )


def listing(post_id: int, viewer: User | None, db: Session) -> list[dict]:
    """Who reacted and what they said, newest first. Blocked people either way
    and hidden accounts are left out."""
    from app.blocks.service import blocked_either_way

    hidden = blocked_either_way(int(viewer.id), db) if viewer is not None else set()
    rows = (
        db.query(PostReaction, User)
        .join(User, User.id == PostReaction.user_id)
        .filter(PostReaction.post_id == post_id, User.is_hidden.is_not(True))
        .order_by(PostReaction.created_at.desc(), PostReaction.id.desc())
        .limit(LIST_LIMIT)
        .all()
    )
    return [
        {
            "username": who.username,
            "kind": reaction.kind,
            "note": reaction.note,
            "created_at": reaction.created_at,
        }
        for reaction, who in rows
        if who.id not in hidden and reaction.kind in REACTION_KINDS
    ]
