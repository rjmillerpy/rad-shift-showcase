"""Which posts the home feed scores (decided 2026-12-21).

Scoring every post ever written on every request made the feed slower with each
post: at 200,000 posts the site failed at about 50 people online at once on the
planned AWS size. The feed now scores only:

- the newest RECENT_CANDIDATES posts,
- the TOP_CANDIDATES most-engaged older posts the reader hasn't been shown yet
  (signed out: the most engaged, full stop), and
- the reader's own posts from the last hour, which go on top.

The order among them is unchanged (app/posts/feeds.py). Both lists come from
indexes (ix_posts_feed and ix_posts_engagement), so the cost stays flat however
many posts exist.
"""

import time
from typing import Any

from sqlalchemy import exists, literal_column, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.auth.models import User

from .models import PostModel, PostSeen

RECENT_CANDIDATES = 3000
TOP_CANDIDATES = 300
MAX_SEEN_AT_ONCE = 100
SEEN_KEEP_SECONDS = 180 * 24 * 60 * 60

# All reactions counted alike, for choosing candidates only (the feed's own
# score then weighs them per the reader's settings). Must match the expression
# of ix_posts_engagement in alembic/versions/d7e8f9a0b1c2 for Postgres to use it.
ENGAGEMENT_SQL = (
    "(coalesce(posts.likes, 0) + coalesce(posts.reposts, 0) + coalesce(posts.shares, 0)"
    " + coalesce(posts.saves, 0) + coalesce(posts.laughs, 0))"
)


def _top_level(db: Session) -> Any:
    return db.query(PostModel.id).filter(
        PostModel.is_draft == False,  # noqa: E712
        PostModel.is_reply == False,  # noqa: E712
    )


def candidate_ids(db: Session, viewer: User | None, own_since: int) -> set[int]:
    """The ids of the posts the home feed should score for `viewer`."""
    recent = (
        _top_level(db)
        .order_by(PostModel.unix_timestamp.desc(), PostModel.id.desc())
        .limit(RECENT_CANDIDATES)
    )
    top = _top_level(db)
    if viewer is not None:
        shown = exists().where(PostSeen.user_id == viewer.id, PostSeen.post_id == PostModel.id)
        top = top.filter(~shown)
    top = top.order_by(literal_column(ENGAGEMENT_SQL).desc(), PostModel.id.desc()).limit(
        TOP_CANDIDATES
    )
    ids = {row[0] for row in recent} | {row[0] for row in top}
    if viewer is not None:
        own = db.query(PostModel.id).filter(
            PostModel.user_id == viewer.id, PostModel.unix_timestamp >= own_since
        )
        ids |= {row[0] for row in own}
    return ids


def record_seen(user: User, post_ids: list[int], db: Session) -> int:
    """Note that these posts were shown to `user`; returns how many were new."""
    wanted = list(dict.fromkeys(post_ids))[:MAX_SEEN_AT_ONCE]
    if not wanted:
        return 0
    real: list[int] = list(
        db.execute(select(PostModel.id).where(PostModel.id.in_(wanted))).scalars()
    )
    if not real:
        return 0
    now = int(time.time())
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    statement = (
        insert(PostSeen)
        .values([{"user_id": user.id, "post_id": post_id, "seen_at": now} for post_id in real])
        .on_conflict_do_nothing(index_elements=["user_id", "post_id"])
    )
    result: Any = db.execute(statement)
    db.commit()
    return int(result.rowcount or 0)


def forget_old_seen(db: Session) -> None:
    """Drop what was shown long ago, so very old popular posts may come round again."""
    cutoff = int(time.time()) - SEEN_KEEP_SECONDS
    seen_at: Any = PostSeen.seen_at
    db.query(PostSeen).filter(seen_at < cutoff).delete(synchronize_session=False)
    db.commit()
