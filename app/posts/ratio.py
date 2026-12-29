"""Ratios: when a post draws more replies than likes.

A post is ratioed when its replies outnumber its likes and it has at least
RATIO_MIN_REPLIES replies (decided 2026-12-04). You ratio someone when your
reply to their ratioed post has more likes than the post itself: the crowd
sided with you.

Dunk mode (opt-in) turns these into moments: a dunk animation the first time
you're ratioed or ratio someone. Each moment has a key, remembered once
shown, so it plays once. Everything here reads a bounded window of posts.
"""

import time
from typing import Any, cast

from sqlalchemy import ColumnElement, func
from sqlalchemy.orm import Session, aliased

from app.auth.models import User

from .constants import (
    DUNK_WINDOW_DAYS,
    MAX_DUNKS_AT_ONCE,
    MAX_DUNKS_REMEMBERED,
    RATIO_MIN_REPLIES,
)
from .models import PostModel

SECONDS_PER_DAY = 86_400
RATIOED = "ratioed"  # your post was ratioed
YOU_RATIOED = "you_ratioed"  # your reply ratioed someone's post


def is_ratioed(likes: int, replies: int) -> bool:
    return replies >= RATIO_MIN_REPLIES and replies > likes


def _since(now: int, days: int) -> ColumnElement[bool]:
    return cast(ColumnElement[bool], PostModel.unix_timestamp >= now - days * SECONDS_PER_DAY)


def _reply_counts(db: Session) -> Any:
    """Replies per post (published ones only), as a subquery: parent_id, replies."""
    reply = aliased(PostModel)
    return (
        db.query(reply.parent_post_id.label("parent_id"), func.count(reply.id).label("replies"))
        .filter(reply.is_reply == True, reply.is_draft == False)  # noqa: E712
        .group_by(reply.parent_post_id)
        .subquery()
    )


def _ratioed_filter(counts: Any, likes: Any) -> list[Any]:
    return [counts.c.replies >= RATIO_MIN_REPLIES, counts.c.replies > func.coalesce(likes, 0)]


def ratioed_posts(user_id: int, db: Session, now: int, days: int, limit: int) -> list[Any]:
    """The user's own posts that were ratioed, newest first."""
    counts = _reply_counts(db)
    return (
        db.query(PostModel.id, PostModel.text, PostModel.likes, counts.c.replies)
        .join(counts, counts.c.parent_id == PostModel.id)
        .filter(
            PostModel.user_id == user_id,
            PostModel.is_draft == False,  # noqa: E712
            _since(now, days),
            *_ratioed_filter(counts, PostModel.likes),
        )
        .order_by(PostModel.unix_timestamp.desc(), PostModel.id.desc())
        .limit(limit)
        .all()
    )


def ratios_won(user_id: int, db: Session, now: int, days: int, limit: int) -> list[Any]:
    """Others' ratioed posts where the user's reply out-liked the post, newest reply first."""
    counts = _reply_counts(db)
    parent = aliased(PostModel)
    author = aliased(User)
    return (
        db.query(
            PostModel.id.label("reply_id"),
            PostModel.text.label("reply_text"),
            parent.id.label("post_id"),
            parent.text.label("post_text"),
            author.username.label("post_author"),
        )
        .join(parent, PostModel.parent_post_id == parent.id)
        .join(author, author.id == parent.user_id)
        .join(counts, counts.c.parent_id == parent.id)
        .filter(
            PostModel.user_id == user_id,
            PostModel.is_reply == True,  # noqa: E712
            PostModel.is_draft == False,  # noqa: E712
            parent.user_id != user_id,
            _since(now, days),
            func.coalesce(PostModel.likes, 0) > func.coalesce(parent.likes, 0),
            *_ratioed_filter(counts, parent.likes),
        )
        .order_by(PostModel.unix_timestamp.desc(), PostModel.id.desc())
        .limit(limit)
        .all()
    )


def _seen(user: User) -> list[str]:
    stored: Any = user.dunks_seen or []
    return [key for key in stored if isinstance(key, str)]


def pending_dunks(user: User, db: Session, now: int | None = None) -> list[dict]:
    """Ratio moments the user hasn't been shown yet; none unless Dunk mode is on."""
    if not user.dunk_mode:
        return []
    moment = int(time.time()) if now is None else now
    seen = set(_seen(user))
    uid = int(user.id)
    dunks = [
        {"key": f"r:{row.id}", "kind": RATIOED, "post_id": row.id, "post_text": row.text,
         "post_author": user.username, "reply_text": None}
        for row in ratioed_posts(uid, db, moment, DUNK_WINDOW_DAYS, MAX_DUNKS_REMEMBERED)
    ] + [
        {"key": f"w:{row.reply_id}", "kind": YOU_RATIOED, "post_id": row.post_id,
         "post_text": row.post_text, "post_author": row.post_author, "reply_text": row.reply_text}
        for row in ratios_won(uid, db, moment, DUNK_WINDOW_DAYS, MAX_DUNKS_REMEMBERED)
    ]  # fmt: skip
    return [d for d in dunks if d["key"] not in seen][:MAX_DUNKS_AT_ONCE]


def mark_dunks_seen(user: User, keys: list[str], db: Session) -> None:
    """Remember these as shown; only the newest MAX_DUNKS_REMEMBERED are kept."""
    merged = _seen(user) + [key for key in keys if key not in set(_seen(user))]
    user.dunks_seen = merged[-MAX_DUNKS_REMEMBERED:]  # type: ignore[assignment]
    db.commit()
