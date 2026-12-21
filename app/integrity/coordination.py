"""Finding accounts that react in lockstep, and damping what they do.

Campaigns, bot rings and astroturfing all have one tell that ordinary
people with shared tastes don't: the same accounts reacting to the same
posts within minutes of each other, post after post. Who runs a ring can't
be detected, so nothing here looks at who; only at that timing.

A pair of accounts is linked when they reacted (like, save, laugh, repost or
share) to at least MIN_SHARED of the same posts within WINDOW_SECONDS of each
other in the last LOOKBACK_DAYS. Linked accounts form groups; a group of
MIN_MEMBERS or more becomes a cluster. Nobody is banned for it: their likes
and reposts stop counting in the ranked feed (app/posts/feeds.py) and the
cluster waits for a moderator, who clears it (ordinary people: counted again)
or confirms it. Both decisions go into the chained moderation log.

Runs hourly with the janitor (app/groups/janitor.py).
"""

import time
from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import Any

from sqlalchemy import func, literal, select, union_all
from sqlalchemy.orm import Session

from app.integrity.models import CLEARED, CONFIRMED, OPEN, CoordinationCluster
from app.posts.models import PostLaugh, PostLike, PostSave, PostShare, Repost

WINDOW_SECONDS = 5 * 60
MIN_SHARED = 5
MIN_MEMBERS = 3
LOOKBACK_DAYS = 7
# Past this many reactions on one post, only the first ones are paired: a
# post that goes viral can't make everyone who liked it look linked.
MAX_PAIRED_PER_POST = 300
DAMPED = (OPEN, CONFIRMED)


def _reactions(db: Session, since: int) -> Iterable[tuple[int, int, int]]:
    """(post id, time, user id) of every timed reaction since `since`."""
    sources: list[tuple[Any, str, str]] = [
        (PostLike.__table__, "post_id", "created_at"),
        (PostSave.__table__, "post_id", "created_at"),
        (PostLaugh.__table__, "post_id", "created_at"),
        (Repost.__table__, "original_post_id", "unix_timestamp"),
        (PostShare.__table__, "post_id", "timestamp"),
    ]
    parts = [
        select(table.c[post], table.c[when], table.c.user_id).where(table.c[when] >= since)
        for table, post, when in sources
    ]
    return [tuple(row) for row in db.execute(union_all(*parts))]


def _pair_counts(rows: Iterable[tuple[int, int, int]]) -> Counter[tuple[int, int]]:
    """For each pair of accounts, on how many posts both reacted within the window."""
    first: dict[int, dict[int, int]] = defaultdict(dict)
    for post_id, when, user_id in rows:
        if post_id is None or user_id is None or when is None:
            continue
        seen = first[post_id]
        if user_id not in seen or when < seen[user_id]:
            seen[user_id] = int(when)
    pairs: Counter[tuple[int, int]] = Counter()
    for seen in first.values():
        timeline = sorted((when, user) for user, when in seen.items())[:MAX_PAIRED_PER_POST]
        linked: set[tuple[int, int]] = set()
        for i, (when, user) in enumerate(timeline):
            for later, other in timeline[i + 1 :]:
                if later - when > WINDOW_SECONDS:
                    break
                linked.add((min(user, other), max(user, other)))
        pairs.update(linked)
    return pairs


def find_clusters(db: Session, now: int) -> list[tuple[list[int], int]]:
    """Groups of accounts in lockstep: (sorted member ids, shared posts of the closest pair)."""
    since = now - LOOKBACK_DAYS * 86_400
    edges = {pair: n for pair, n in _pair_counts(_reactions(db, since)).items() if n >= MIN_SHARED}
    parent: dict[int, int] = {}

    def root(x: int) -> int:
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in edges:
        parent[root(a)] = root(b)
    groups: dict[int, list[int]] = defaultdict(list)
    for user in parent:
        groups[root(user)].append(user)
    found = []
    for members in groups.values():
        if len(members) >= MIN_MEMBERS:
            inside = set(members)
            strongest = max(n for (a, b), n in edges.items() if a in inside and b in inside)
            found.append((sorted(members), strongest))
    return sorted(found)


def detect(db: Session, now: int | None = None) -> int:
    """Record new clusters for moderators. Returns how many were new.

    A group whose accounts were all in a cluster a moderator already looked
    at, or in one still waiting, isn't recorded again.
    """
    now = int(time.time()) if now is None else now
    known = [set(c.members) for c in db.query(CoordinationCluster).all()]
    new = 0
    for members, shared in find_clusters(db, now):
        if any(set(members) <= seen for seen in known):
            continue
        db.add(
            CoordinationCluster(
                detected_at=now,
                status=OPEN,
                members=members,
                shared_posts=shared,
                evidence={"window_seconds": WINDOW_SECONDS, "lookback_days": LOOKBACK_DAYS},
            )
        )
        known.append(set(members))
        new += 1
    db.commit()
    return new


def detect_hourly(db: Session) -> None:
    """For the janitor, which runs hourly."""
    detect(db)


def damped_accounts(db: Session) -> set[int]:
    """Accounts whose reactions don't count in ranking: members of open or confirmed clusters."""
    rows = db.query(CoordinationCluster.members).filter(CoordinationCluster.status.in_(DAMPED))
    return {int(user) for (members,) in rows for user in members}


def damped_counts(db: Session) -> Any:
    """Per post, the likes and reposts from damped accounts (columns post_id,
    likes, reposts): a subquery, or None when no account is damped."""
    users = damped_accounts(db)
    if not users:
        return None
    likes: Any = select(
        PostLike.post_id.label("post_id"), literal(1).label("like"), literal(0).label("repost")
    )
    reposts = select(
        Repost.original_post_id.label("post_id"),
        literal(0).label("like"),
        literal(1).label("repost"),
    )
    both = union_all(
        likes.where(PostLike.user_id.in_(users)), reposts.where(Repost.user_id.in_(users))
    ).subquery()
    return (
        select(
            both.c.post_id,
            func.sum(both.c.like).label("likes"),
            func.sum(both.c.repost).label("reposts"),
        )
        .group_by(both.c.post_id)
        .subquery()
    )


__all__ = ["CLEARED", "CONFIRMED", "OPEN", "damped_accounts", "damped_counts", "detect"]
