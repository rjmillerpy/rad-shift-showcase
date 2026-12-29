"""The sign-up steps (roadmap Phase 3, "Full control of your feed"; owner decided 2026-12-28).

Everyone is asked about their interests, also people who keep the algorithm,
so their feed starts on topics they picked: the picks become their "more"
topics (preferred_categories). Then accounts to follow are suggested from those
answers: people and sources who post on them lately, each with a plain reason.

Suggestions keep adults and under-18s apart in both directions, as group chats
do (owner decided 2026-12-28). Anyone whose age isn't known counts as an adult,
as in group chats (app/groups/ages.py). Nobody blocked either way, nobody
already followed, nobody hidden, and posts marked blackpill don't count.
"""

import time
import typing
from datetime import date

from sqlalchemy import ColumnElement, Select, distinct, func, or_, select
from sqlalchemy.orm import Session

from app.auth.age import ADULT_AGE, today
from app.auth.models import User, followers
from app.blocks.service import blocked_either_way
from app.groups.ages import is_minor
from app.posts.models import PostModel, PostTopic
from app.posts.tailoring import MAX_PREFERRED, reader_settings
from app.posts.topics import normalize_topic

TOPIC_DAYS = 30
MAX_TOPICS = 40
MAX_PICKS = 30
MAX_PICK_LENGTH = 40
MAX_SUGGESTIONS = 12
DAY = 86_400
# The topic list is the same for everyone: worked out once a minute, not per request.
TOPICS_CACHE_SECONDS = 60
_topics_cache: dict[str, tuple[float, list[str]]] = {}


def _since() -> int:
    return int(time.time()) - TOPIC_DAYS * DAY


def _live_posts(db: Session):
    hidden: Select[tuple[int]] = select(User.id).where(User.is_hidden)
    recent = typing.cast(ColumnElement[bool], PostModel.unix_timestamp >= _since())
    return (
        db.query(PostModel.id, PostModel.user_id)
        .filter(
            recent,
            PostModel.is_draft.is_(False),
            PostModel.blackpill.is_(None),
            PostModel.user_id.not_in(hidden),
        )
        .subquery()
    )


def popular_topics(db: Session) -> list[str]:
    """The topics most posted about lately, to pick from (cached a minute)."""
    cached = _topics_cache.get("all")
    if cached and time.monotonic() - cached[0] < TOPICS_CACHE_SECONDS:
        return cached[1]
    topics = _count_topics(db)
    _topics_cache["all"] = (time.monotonic(), topics)
    return topics


def _count_topics(db: Session) -> list[str]:
    live = _live_posts(db)
    count = func.count().label("n")
    rows = (
        db.query(PostTopic.topic, count)
        .join(live, live.c.id == PostTopic.post_id)
        .group_by(PostTopic.topic)
        .order_by(count.desc(), PostTopic.topic)
        .limit(MAX_TOPICS)
    )
    return [topic for topic, _ in rows]


def clean_picks(picks: list[str]) -> list[str]:
    """Lowercase, trimmed, no "#", no repeats, in the order given."""
    seen: list[str] = []
    for raw in picks:
        pick = raw.strip().lstrip("#").strip().lower()[:MAX_PICK_LENGTH]
        if pick and pick not in seen:
            seen.append(pick)
    return seen[:MAX_PICKS]


def save_interests(user: User, picks: list[str], db: Session) -> list[str]:
    """Add the picks to the person's "more" topics (keeps any they already had).

    The list never grows past MAX_PREFERRED, the same cap Settings uses.
    """
    settings = dict(reader_settings(user))
    preferred = list(settings.get("preferred_categories") or [])
    have = {normalize_topic(t) for t in preferred}
    blocked = {
        normalize_topic(t)
        for t in [
            *(settings.get("blocked_categories") or []),
            *(settings.get("less_categories") or []),
        ]
    }
    for pick in clean_picks(picks):
        if len(preferred) >= MAX_PREFERRED:
            break
        topic = normalize_topic(pick)
        if topic and topic not in have and topic not in blocked:
            preferred.append(pick)
            have.add(topic)
    user.algo_settings = {**settings, "preferred_categories": preferred}  # type: ignore[assignment]
    db.commit()
    return preferred


def _adult_born_by() -> date:
    """Born on or before this day: 18 or over today."""
    now = today()
    try:
        return now.replace(year=now.year - ADULT_AGE)
    except ValueError:  # 29 February
        return now.replace(year=now.year - ADULT_AGE, day=28)


def _same_age_group(me: User):
    born_by = _adult_born_by()
    born = typing.cast(ColumnElement[date], User.birthdate)
    if is_minor(me):
        return born > born_by
    return or_(born.is_(None), born <= born_by)


def suggestions(me: User, picks: list[str], db: Session) -> list[dict[str, typing.Any]]:
    """Accounts posting on the picked topics lately, most posts first, with why."""
    topics = clean_picks(picks)
    if not topics:
        return []
    me_id = typing.cast(int, me.id)
    followed = db.query(followers.c.followed_id).filter(followers.c.follower_id == me_id)
    leave_out = blocked_either_way(me_id, db) | {me_id}
    live = _live_posts(db)
    on_topic = (
        db.query(live.c.user_id, live.c.id.label("post_id"), PostTopic.topic)
        .join(PostTopic, PostTopic.post_id == live.c.id)
        .join(User, User.id == live.c.user_id)
        .filter(
            PostTopic.topic.in_(topics),
            User.id.not_in(leave_out),
            User.id.not_in(followed),
            _same_age_group(me),
        )
        .subquery()
    )
    # Rank in the database by distinct posts (a post on three picked topics is
    # still one post): only the top accounts are loaded, however popular a topic.
    total = func.count(distinct(on_topic.c.post_id)).label("n")
    top = (
        db.query(on_topic.c.user_id, total)
        .group_by(on_topic.c.user_id)
        .order_by(total.desc(), on_topic.c.user_id)
        .limit(MAX_SUGGESTIONS)
        .all()
    )
    ids = [user_id for user_id, _ in top]
    posts_by: dict[int, int] = {row[0]: row[1] for row in top}
    if not ids:
        return []
    counts: dict[int, dict[str, int]] = {user_id: {} for user_id in ids}
    for user_id, topic, n in (
        db.query(on_topic.c.user_id, on_topic.c.topic, func.count())
        .filter(on_topic.c.user_id.in_(ids))
        .group_by(on_topic.c.user_id, on_topic.c.topic)
    ):
        counts[user_id][topic] = n
    users = {u.id: u for u in db.query(User).filter(User.id.in_(ids))}
    ranked = sorted(
        ((users[i], counts[i]) for i in ids),
        key=lambda item: (-posts_by[typing.cast(int, item[0].id)], item[0].username),
    )
    return [
        {
            "username": user.username,
            "bio": user.bio,
            "profile_picture_url": user.profile_picture_url,
            "automated": bool(user.is_automated),
            "topics": sorted(counts, key=lambda t: (-counts[t], t)),
            "reason": _reason(counts, bool(user.is_automated)),
        }
        for user, counts in ranked
    ]


def _reason(counts: dict[str, int], automated: bool) -> str:
    top = sorted(counts, key=lambda t: (-counts[t], t))[:2]
    about = " and ".join(top)
    return f"{'shares' if automated else 'posts'} about {about}"
