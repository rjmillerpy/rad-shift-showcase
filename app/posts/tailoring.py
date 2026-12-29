"""Tailored feeds: the reader's algo settings applied to ranking and filtering.

Boosts multiply a post's positive engagement (plus one, so a new post with no
reactions still moves), and the result is added to the feed's score:

    boost = (1 + PREFERRED_BOOST if it has a preferred topic)
          × (1 + FOLLOWED_BOOST if you follow its author)
          × (1 + INTEREST_BOOST × interest_adaptation × affinity)
          × (1 + RANDOM_SPREAD × randomness × jitter)
    score = feed score + (boost − 1) × (positive engagement + 1)

Affinity is how much of your recent reactions went to the post's best topic
(1 for your top topic). Jitter is a fixed number per post, reader and day,
so paging through a feed never repeats or skips a post.

Also here: blocked topics leave every feed's ranked results, reacted-to
posts can be hidden (nothing records which posts you only scrolled past),
and category diversity spreads a page's topics out.

The reader sets the boost sizes, which reactions teach the feed, and can pause
learning or switch the algorithm off (roadmap Phase 3, "Full control of your
feed", owner decided 2026-12-28). The defaults are what the feed always did.
"""

import time
import typing
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Float, Select, and_, case, cast, exists, func, literal, select, union_all
from sqlalchemy.orm import Query, Session

from app.auth.models import User, followers

from .models import PostLaugh, PostLike, PostModel, PostSave, PostShare, PostTopic, Repost
from .topics import normalize_topic

PREFERRED_BOOST = 1.0  # a preferred topic doubles what engagement earns
FOLLOWED_BOOST = 0.5
INTEREST_BOOST = 2.0  # at full adaptation, your top topic triples it
RANDOM_SPREAD = 1.0  # at full randomness, up to double
# Interests come from this many of your latest reactions of each kind.
INTEREST_REACTIONS = 200
INTEREST_TOPICS = 20
# What a reader may set the boost sizes to (the defaults above sit inside).
MAX_TOPIC_BOOST = 3.0
MAX_INTEREST_BOOST = 4.0
# Reaction kinds that can teach the feed, as settings name them.
LEARN_KINDS = ("liked", "laughed", "saved", "shared", "reposted")
# Most "more" topics a reader may keep (sign-up and Settings share it).
MAX_PREFERRED = 50
# Most posts in a row from one author a reader may ask for (0: no limit).
MAX_IN_A_ROW = 5
# How the topic list changes: learned live, only what you add, or kept as it was.
LIST_MODES = ("automatic", "manual", "frozen")
# A topic set to "less" counts this much of what engagement earns (pushed down).
LESS_FACTOR = 0.5
# Limits on the automatic rules a reader may set.
MAX_MIN_REACTIONS = 50
MAX_FADE_DAYS = 365
MAX_LIST_TOPICS = 100
# At full diversity, a topic waits this many slots before it appears again.
MAX_DIVERSITY_GAP = 3
_JITTER_PRIME = 1_000_003
_JITTER_MULTIPLIER = 2_654_435_761  # Knuth's multiplicative hash
_DAY_SECONDS = 86_400


@dataclass(frozen=True)
class Tailoring:
    preferred: tuple[str, ...] = ()
    blocked: tuple[str, ...] = ()
    followed_boost: bool = True
    interest: float = 0.5
    randomness: float = 0.1
    diversity: float = 0.5
    hide_reacted: bool = False
    preferred_boost: float = PREFERRED_BOOST
    followed_strength: float = FOLLOWED_BOOST
    interest_boost: float = INTEREST_BOOST
    learn_from: tuple[str, ...] = LEARN_KINDS
    learning_paused: bool = False
    no_algorithm: bool = False
    less: tuple[str, ...] = ()
    list_mode: str = "automatic"
    min_reactions: int = 1
    fade_days: int = 0  # 0: reactions never fade (only the latest INTEREST_REACTIONS count)
    max_topics: int = INTEREST_TOPICS
    frozen: tuple[tuple[str, float], ...] = ()

    @property
    def learns(self) -> bool:
        """Whether recent reactions shape the feed live."""
        return (
            not (self.no_algorithm or self.learning_paused)
            and self.list_mode == "automatic"
            and bool(self.learn_from)
        )

    @property
    def declined(self) -> frozenset[str]:
        """Topics the reader turned down: never learned back by themselves."""
        return frozenset(self.less) | frozenset(self.blocked)

    @classmethod
    def from_settings(cls, settings: dict[str, Any] | None) -> "Tailoring":
        s = settings or {}
        # One level per topic, strongest wins: block, then less, then more.
        blocked = _topics(s.get("blocked_categories"))
        less = tuple(t for t in _topics(s.get("less_categories")) if t not in blocked)
        preferred = tuple(
            t for t in _topics(s.get("preferred_categories")) if t not in blocked and t not in less
        )
        return cls(
            preferred=preferred,
            blocked=blocked,
            followed_boost=bool(s.get("show_followed_boost", cls.followed_boost)),
            interest=_unit(s.get("interest_adaptation", cls.interest)),
            randomness=_unit(s.get("randomness", cls.randomness)),
            diversity=_unit(s.get("category_diversity", cls.diversity)),
            # Stored as hide_seen_posts; see the module docstring.
            hide_reacted=bool(s.get("hide_seen_posts", cls.hide_reacted)),
            preferred_boost=_within(s.get("preferred_boost"), PREFERRED_BOOST, MAX_TOPIC_BOOST),
            followed_strength=_within(s.get("followed_boost"), FOLLOWED_BOOST, MAX_TOPIC_BOOST),
            interest_boost=_within(s.get("interest_boost"), INTEREST_BOOST, MAX_INTEREST_BOOST),
            learn_from=_kinds(s.get("learn_from")),
            learning_paused=bool(s.get("learning_paused", False)),
            no_algorithm=bool(s.get("no_algorithm", False)),
            less=less,
            list_mode=str(s["list_mode"]) if s.get("list_mode") in LIST_MODES else "automatic",
            min_reactions=_count(s.get("topic_min_reactions"), 1, 1, MAX_MIN_REACTIONS),
            fade_days=_count(s.get("topic_fade_days"), 0, 0, MAX_FADE_DAYS),
            max_topics=_count(s.get("max_topics"), INTEREST_TOPICS, 1, MAX_LIST_TOPICS),
            frozen=_frozen(s.get("frozen_topics")),
        )


def reader_settings(viewer: User | None) -> dict[str, Any]:
    """The viewer's algo settings ({} when signed out or never saved)."""
    settings = typing.cast(dict[str, Any] | None, viewer.algo_settings) if viewer else None
    return settings or {}


def filter_posts(
    query: Query[PostModel], tailoring: Tailoring, viewer: User | None, db: Session
) -> Query[PostModel]:
    """Drop posts on blocked topics, and (if chosen) ones the viewer reacted to."""
    if tailoring.blocked:
        on_blocked = (
            select(PostTopic.post_id)
            .where(PostTopic.topic.in_(tailoring.blocked))
            .scalar_subquery()
        )
        query = query.filter(PostModel.id.not_in(on_blocked))
    if tailoring.hide_reacted and viewer is not None:
        query = query.filter(PostModel.id.not_in(_reacted_post_ids(viewer.id)))
    return query


def boost(tailoring: Tailoring, viewer: User | None, positive_engagement, db: Session):
    """What the reader's settings add to a post's score (an SQL expression).

    Nothing for signed-out readers: they have no settings, and a default
    shuffle would make the public feed's order change by the day.
    """
    if viewer is None:
        return literal(0.0)
    factor: Any = literal(1.0)
    if tailoring.preferred and tailoring.preferred_boost:
        more = 1 + tailoring.preferred_boost
        factor = factor * case((_has_topic(tailoring.preferred), more), else_=1.0)
    if tailoring.followed_boost and tailoring.followed_strength:
        follows = exists().where(
            and_(followers.c.follower_id == viewer.id, followers.c.followed_id == PostModel.user_id)
        )
        factor = factor * case((follows, 1 + tailoring.followed_strength), else_=1.0)
    if tailoring.less:
        factor = factor * case((_has_topic(tailoring.less), LESS_FACTOR), else_=1.0)
    using = tailoring.learns or tailoring.list_mode == "frozen"
    learning = tailoring.interest and tailoring.interest_boost and using
    interests = interests_of(viewer, db) if learning else {}
    if interests:
        strength = tailoring.interest_boost * tailoring.interest
        factor = factor * (1 + strength * _affinity(interests))
    if tailoring.randomness:
        viewer_id = typing.cast(int, viewer.id)
        seed = viewer_id * _DAY_SECONDS + int(time.time()) // _DAY_SECONDS
        factor = factor * (1 + RANDOM_SPREAD * tailoring.randomness * jitter(seed))
    return (factor - 1) * (positive_engagement + 1)


def jitter(seed: int):
    """A number in [0, 1) fixed per post and seed (an SQL expression, SQLite and Postgres).

    Integer arithmetic only, which both databases do the same. The squaring
    matters: a linear hash would only rotate one fixed order as the seed changed.
    """
    mixed = (PostModel.id * _JITTER_MULTIPLIER + seed % _JITTER_PRIME) % _JITTER_PRIME
    hashed = (mixed * mixed + PostModel.id) % _JITTER_PRIME
    return cast(hashed, Float) / _JITTER_PRIME


def interests_of(
    viewer: User, db: Session, *, live: bool = False, settings: dict[str, Any] | None = None
) -> dict[str, float]:
    """Topic → share of the viewer's recent reactions, scaled so the top topic is 1.

    Follows the reader's list mode: learned live by their rules (automatic),
    nothing (manual), or the list as it was when they froze it. Never a topic
    they turned down, and nothing while paused or with the algorithm off.
    """
    settings = reader_settings(viewer) if settings is None else settings
    if live:  # what automatic learning finds now, even if paused or off (to freeze it)
        settings = {
            **settings,
            "list_mode": "automatic",
            "learning_paused": False,
            "no_algorithm": False,
        }
    tailoring = Tailoring.from_settings(settings)
    if tailoring.no_algorithm or tailoring.learning_paused:
        return {}
    if tailoring.list_mode == "frozen":
        return {t: share for t, share in tailoring.frozen if t not in tailoring.declined}
    if not tailoring.learns:
        return {}
    totals = {
        topic: sum(kinds.values()) for topic, kinds in learned_counts(viewer, db, settings).items()
    }
    ranked = sorted(
        ((t, n) for t, n in totals.items() if n >= tailoring.min_reactions),
        key=lambda item: (-item[1], item[0]),
    )[: tailoring.max_topics]
    if not ranked:
        return {}
    top = ranked[0][1]
    return {topic: n / top for topic, n in ranked}


def learned_counts(
    viewer: User, db: Session, settings: dict[str, Any] | None = None
) -> dict[str, dict[str, int]]:
    """Topic → reaction kind → posts, from the reactions the reader lets teach the feed.

    The latest INTEREST_REACTIONS of each kind, within the fade window if they
    set one; topics they turned down are left out.
    """
    tailoring = Tailoring.from_settings(reader_settings(viewer) if settings is None else settings)
    since = int(time.time()) - tailoring.fade_days * _DAY_SECONDS if tailoring.fade_days else None
    recent = _recent_by_kind(typing.cast(int, viewer.id), tailoring.learn_from, since)
    count = func.count().label("n")
    rows = (
        db.query(PostTopic.topic, recent.c.kind, count)
        .join(recent, recent.c.post_id == PostTopic.post_id)
        .group_by(PostTopic.topic, recent.c.kind)
        .all()
    )
    out: dict[str, dict[str, int]] = {}
    for topic, kind, n in rows:
        if topic not in tailoring.declined:
            out.setdefault(topic, dict.fromkeys(tailoring.learn_from, 0))[kind] = n
    return out


def _recent_by_kind(user_id: int, kinds: tuple[str, ...], since: int | None):
    selects: list[Select[tuple[int, str]]] = []
    for kind, (model, post_id, row_id) in REACTION_TABLES.items():
        if kind not in kinds:
            continue
        mine = select(post_id.label("post_id")).where(model.user_id == user_id)
        if since is not None:
            mine = mine.where(_reacted_at(model) >= since)
        latest = mine.order_by(row_id.desc()).limit(INTEREST_REACTIONS).subquery()
        selects.append(select(latest.c.post_id, literal(kind).label("kind")))
    return union_all(*selects).subquery()


def diversify(posts: list[PostModel], diversity: float, db: Session) -> list[PostModel]:
    """Reorder one page so a topic doesn't repeat within the last few slots."""
    gap = round(diversity * MAX_DIVERSITY_GAP)
    if gap == 0 or len(posts) < 2:
        return posts
    ids = [typing.cast(int, post.id) for post in posts]
    topics: dict[int, set[str]] = {post_id: set() for post_id in ids}
    rows = db.query(PostTopic.post_id, PostTopic.topic).filter(PostTopic.post_id.in_(ids))
    for post_id, topic in rows:
        topics[post_id].add(topic)
    by_post = dict(zip(ids, posts, strict=True))
    remaining: list[int] = list(ids)
    ordered: list[int] = []
    while remaining:
        recent: set[str] = set().union(*(topics[post_id] for post_id in ordered[-gap:]))
        pick = next((i for i in remaining if not topics[i] & recent), remaining[0])
        remaining.remove(pick)
        ordered.append(pick)
    return [by_post[post_id] for post_id in ordered]


def _has_topic(topics: tuple[str, ...]):
    return exists().where(and_(PostTopic.post_id == PostModel.id, PostTopic.topic.in_(topics)))


def _affinity(interests: dict[str, float]):
    weight = case(
        *((PostTopic.topic == topic, share) for topic, share in interests.items()), else_=0.0
    )
    best = (
        select(func.max(weight))
        .where(PostTopic.post_id == PostModel.id)
        .correlate(PostModel)
        .scalar_subquery()
    )
    return func.coalesce(best, 0.0)


def _reacted_post_ids(user_id: int):
    return union_all(*_reaction_selects(user_id, limit=None)).scalar_subquery()


# Reaction kind (as settings name it) → its table, post id column and row id column.
REACTION_TABLES: dict[str, tuple[Any, Any, Any]] = {
    "liked": (PostLike, PostLike.post_id, PostLike.id),
    "laughed": (PostLaugh, PostLaugh.post_id, PostLaugh.id),
    "saved": (PostSave, PostSave.post_id, PostSave.id),
    "shared": (PostShare, PostShare.post_id, PostShare.id),
    "reposted": (Repost, Repost.original_post_id, Repost.id),
}


def _reaction_selects(user_id: int, limit: int | None, kinds: tuple[str, ...] = LEARN_KINDS):
    selects: list[Select[tuple[int]]] = []
    for kind, (model, post_id, row_id) in REACTION_TABLES.items():
        if kind not in kinds:
            continue
        query: Select[tuple[int]] = select(post_id.label("post_id")).where(model.user_id == user_id)
        if limit is not None:
            # A subquery each, so the limit applies per kind (SQLite needs it wrapped).
            query = select(query.order_by(row_id.desc()).limit(limit).subquery().c.post_id)
        selects.append(query)
    return selects


def _within(raw: Any, default: float, most: float) -> float:
    """A boost size from settings: a number from 0 to `most`, else the default."""
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return default
    return min(max(float(raw), 0.0), most)


def _reacted_at(model: Any) -> Any:
    """When a reaction was made (the tables name the column differently)."""
    for name in ("created_at", "timestamp", "unix_timestamp"):
        if hasattr(model, name):
            return getattr(model, name)
    raise AttributeError(f"{model.__name__} has no time column")


def _count(raw: Any, default: int, least: int, most: int) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int):
        return default
    return min(max(raw, least), most)


def _frozen(raw: Any) -> tuple[tuple[str, float], ...]:
    """The kept list: {"topic": share} as stored when the reader froze it."""
    if not isinstance(raw, dict):
        return ()
    return tuple((str(t), float(v)) for t, v in raw.items() if isinstance(v, int | float) and v > 0)


def _kinds(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, list):
        return LEARN_KINDS
    return tuple(kind for kind in LEARN_KINDS if kind in raw)


def limit_runs(posts: list[PostModel], most: int) -> list[PostModel]:
    """Reorder one page so no author has more than `most` posts in a row (0: no limit).

    Keeps the ranking's order as far as it can: each slot takes the earliest
    post that keeps the run limit and still leaves the rest of the page
    arrangeable; when nothing can, the earliest that keeps the limit now. A
    page that can't be spread (one author left) ends with that author's posts.
    """
    if most <= 0 or len(posts) <= most:
        return posts
    remaining = list(posts)
    ordered: list[PostModel] = []
    while remaining:
        allowed = [p for p in remaining if _run_ok(ordered, p, most)]
        pick = next(
            (p for p in allowed
             if _arrangeable([q for q in remaining if q is not p], ordered + [p], most)),
            allowed[0] if allowed else remaining[0],
        )  # fmt: skip
        remaining.remove(pick)
        ordered.append(pick)
    return ordered


def _run(ordered: list[PostModel]) -> tuple[Any, int]:
    """The author of the run the page ends with, and how long it is."""
    if not ordered:
        return None, 0
    author, length = ordered[-1].user_id, 0
    for post in reversed(ordered):
        if post.user_id != author:
            break
        length += 1
    return author, length


def _run_ok(ordered: list[PostModel], post: PostModel, most: int) -> bool:
    author, length = _run(ordered)
    return post.user_id != author or length < most


def _arrangeable(rest: list[PostModel], ordered: list[PostModel], most: int) -> bool:
    """Whether `rest` can follow `ordered` with no run longer than `most`."""
    author, length = _run(ordered)
    counts: dict[Any, int] = {}
    for post in rest:
        counts[post.user_id] = counts.get(post.user_id, 0) + 1
    for who, count in counts.items():
        others = len(rest) - count
        slots = (most - length) + most * others if who == author else most * (others + 1)
        if count > slots:
            return False
    return True


def _topics(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, list):
        return ()
    topics = (normalize_topic(item) for item in raw if isinstance(item, str))
    return tuple(dict.fromkeys(topic for topic in topics if topic))


def _unit(raw: Any) -> float:
    try:
        return min(1.0, max(0.0, float(raw)))
    except (TypeError, ValueError):
        return 0.0
