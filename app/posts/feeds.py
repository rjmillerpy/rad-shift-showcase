"""Feed queries — every "list N posts filtered / ordered by X" path."""

import time
from dataclasses import dataclass

from sqlalchemy import and_, case, func
from sqlalchemy.orm import Query, Session, joinedload

from app.auth.models import User
from app.common.utils import paginate
from app.engagement.trending import ranked_post_ids
from app.integrity.coordination import damped_counts
from app.safety.blackpill import hide_blackpill
from app.safety.bleak import LOOKBACK_PAGES, pages_before, space_page

from .candidates import candidate_ids
from .constants import MEDIA_TYPE_FILTERS
from .models import PostModel, PostSave, Repost
from .schema import PostResponse
from .serializer import (
    _exclude_drafts_query,
    _exclude_slopped_query,
    build_post_responses,
    by_active_authors,
    get_ordered_model,
)
from .slop import (
    ai_content_setting,
    apply_ai_setting,
    counted_flags,
    rank_key,
    rank_keys,
    slop_ordering,
)
from .tailoring import (
    MAX_IN_A_ROW,
    Tailoring,
    boost,
    diversify,
    filter_posts,
    limit_runs,
    reader_settings,
)

# Recency multiplier used when translating a unix-timestamp column into a
# score contribution comparable to engagement counts.
_RECENCY_TIMESTAMP_DIVISOR = 100_000.0

# How long your own post stays at the top of your feed, where you look for it
# after posting. Then it ranks like any other.
OWN_POST_ON_TOP_SECONDS = 3600


@dataclass(frozen=True)
class AlgoWeights:
    """Per-user weights applied to the algorithmic feed's ranking formula.

    Parsed once from `user.algo_settings` at query time. Keeping this as a
    typed value object (rule 43 — extract complex boolean/arithmetic into
    named variables) makes the ranking arithmetic in `_algo_score_query`
    readable and lets the tests instantiate weights directly.
    """

    like: float = 1.0
    repost: float = 1.0
    share: float = 1.0
    laugh: float = 0.5
    save: float = 0.5
    slop: float = 0.0
    recency: float = 0.3

    @classmethod
    def from_settings(cls, settings: dict | None) -> "AlgoWeights":
        s = settings or {}
        return cls(
            like=float(s.get("like_weight", cls.like)),
            repost=float(s.get("repost_weight", cls.repost)),
            share=float(s.get("share_weight", cls.share)),
            laugh=float(s.get("laugh_weight", cls.laugh)),
            save=float(s.get("save_weight", cls.save)),
            slop=float(s.get("slop_weight", cls.slop)),
            recency=float(s.get("recency_weight", cls.recency)),
        )


def _base_feed_query(db: Session) -> Query[PostModel]:
    return by_active_authors(
        db.query(PostModel)
        .options(joinedload(PostModel.user), joinedload(PostModel.parent_post))
        .filter(PostModel.is_reply == False)  # noqa: E712
    )


def get_replies_formatted(
    parent_post_id: int,
    db: Session,
    current_user: User | None = None,
    desc: bool = True,
) -> list[PostResponse]:
    base_query = by_active_authors(
        db.query(PostModel).filter(
            PostModel.parent_post_id == parent_post_id,
            PostModel.is_reply == True,  # noqa: E712
        )
    )
    drafts_excluded = _exclude_drafts_query(base_query)
    replies = (
        _exclude_slopped_query(drafts_excluded, current_user, db)
        .order_by(*get_ordered_model(desc))
        .all()
    )
    return build_post_responses(replies, current_user, db)


def get_all_posts_formatted(
    db: Session,
    current_user: User | None = None,
    desc: bool = True,
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[PostResponse], bool]:
    base_query = _base_feed_query(db).order_by(*get_ordered_model(desc))
    filtered = hide_blackpill(
        _exclude_slopped_query(_exclude_drafts_query(base_query), current_user, db), current_user
    )
    posts, has_more = spaced_page(filtered, offset, limit)
    return build_post_responses(posts, current_user, db), has_more


def get_media_posts_formatted(
    db: Session,
    current_user: User | None = None,
    media_type: str = "all",
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[PostResponse], bool]:
    """Return posts with audio/video, optionally filtered by media type."""
    base_query = _base_feed_query(db).order_by(*get_ordered_model(True))
    media_filter = MEDIA_TYPE_FILTERS.get(media_type, MEDIA_TYPE_FILTERS["all"])
    base_query = media_filter(base_query)
    filtered = hide_blackpill(
        _exclude_slopped_query(_exclude_drafts_query(base_query), current_user, db), current_user
    )
    posts, has_more = spaced_page(filtered, offset, limit)
    return build_post_responses(posts, current_user, db), has_more


def _repost_map_for_followed(
    followed_users: list,
    db: Session,
) -> tuple[dict, list[int]]:
    followed_ids = [u.id for u in followed_users]
    reposts = db.query(Repost).filter(Repost.user_id.in_(followed_ids)).all()
    user_map = {u.id: u.username for u in followed_users}
    repost_map: dict[int, list[str]] = {}
    reposted_post_ids: list[int] = []
    for r in reposts:
        username = user_map.get(r.user_id)
        if not username:
            continue
        reposted_post_ids.append(r.original_post_id)
        repost_map.setdefault(r.original_post_id, []).append(username)
    return repost_map, reposted_post_ids


def get_followed_posts_formatted(
    current_user: User,
    db: Session,
    desc: bool = True,
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[PostResponse], bool]:
    base_query, repost_map = _followed_query(current_user, db, desc)
    filtered = hide_blackpill(
        _exclude_slopped_query(_exclude_drafts_query(base_query), current_user, db), current_user
    )
    posts, has_more = spaced_page(filtered, offset, limit)
    return build_post_responses(posts, current_user, db, repost_map=repost_map), has_more


def _followed_query(
    current_user: User, db: Session, desc: bool = True
) -> tuple[Query[PostModel], dict]:
    """Posts by, or reposted by, people the reader follows, newest first."""
    followed_users = current_user.followed
    followed_ids = [u.id for u in followed_users]
    repost_map, reposted_post_ids = _repost_map_for_followed(followed_users, db)
    query = (
        _base_feed_query(db)
        .filter(PostModel.user_id.in_(followed_ids) | PostModel.id.in_(reposted_post_ids))
        .order_by(*get_ordered_model(desc))
    )
    return query, repost_map


def _no_algorithm_feed(
    current_user: User, db: Session, offset: int, limit: int
) -> tuple[list[PostResponse], bool]:
    """Newest first from people you follow, still with every filter you chose."""
    query, repost_map = _followed_query(current_user, db)
    posts, has_more = spaced_page(visible_to(query, current_user, db), offset, limit)
    return build_post_responses(posts, current_user, db, repost_map=repost_map), has_more


def _algo_score_query(
    db: Session, weights: AlgoWeights, settings: dict, viewer: User | None
) -> Query[PostModel]:
    """The base feed query: slop placed per app/posts/slop.py, then the tailored score."""
    flags = counted_flags(db)
    positive_engagement = (
        func.coalesce(PostModel.likes, 0) * weights.like
        + func.coalesce(PostModel.reposts, 0) * weights.repost
        + func.coalesce(PostModel.shares, 0) * weights.share
        + func.coalesce(PostModel.laughs, 0) * weights.laugh
        + func.coalesce(PostModel.saves, 0) * weights.save
    )
    # Likes and reposts from accounts in a coordination cluster don't count (app/integrity).
    damped = damped_counts(db)
    if damped is not None:
        positive_engagement = (
            positive_engagement
            - func.coalesce(damped.c.likes, 0) * weights.like
            - func.coalesce(damped.c.reposts, 0) * weights.repost
        )
    engagement = positive_engagement - func.coalesce(flags.c.flags, 0) * weights.slop
    recency_score = (
        func.coalesce(PostModel.unix_timestamp, 0) / _RECENCY_TIMESTAMP_DIVISOR * weights.recency
    )
    tailored = boost(Tailoring.from_settings(settings), viewer, positive_engagement, db)
    score = engagement + recency_score + tailored

    return by_active_authors(
        _with_damped(db.query(PostModel).outerjoin(flags, PostModel.id == flags.c.post_id), damped)
        .options(joinedload(PostModel.user), joinedload(PostModel.parent_post))
        .filter(PostModel.is_reply == False)  # noqa: E712
    ).order_by(
        *_own_new_posts_first(viewer),
        _slop_key(flags.c.flags, settings).asc(),
        score.desc(),
        PostModel.unix_timestamp.desc(),
        PostModel.id.desc(),
    )


def _with_damped(query: Query[PostModel], damped) -> Query[PostModel]:  # type: ignore[no-untyped-def]
    return query if damped is None else query.outerjoin(damped, PostModel.id == damped.c.post_id)


def _own_new_since(viewer: User | None = None) -> int:
    """Own posts newer than this go on top; never, for a reader who turned it off."""
    now = int(time.time())
    if viewer is not None and not reader_settings(viewer).get("own_post_on_top", True):
        return now + 1
    return now - OWN_POST_ON_TOP_SECONDS


def _own_new_posts_first(viewer: User | None) -> list:
    """Sort keys that put the viewer's own new posts on top, newest first (none signed out)."""
    if viewer is None:
        return []
    own_new = and_(
        PostModel.user_id == viewer.id, PostModel.unix_timestamp >= _own_new_since(viewer)
    )
    return [case((own_new, PostModel.unix_timestamp), else_=0).desc()]


def _count_own_new(posts: list[PostModel], viewer: User | None) -> int:
    """How many posts at the start of a page are there for being the viewer's own and new."""
    since = _own_new_since(viewer)
    count = 0
    for post in posts:
        if viewer is None or post.user_id != viewer.id or (post.unix_timestamp or 0) < since:
            break
        count += 1
    return count


def _chronological_query(db: Session, settings: dict, viewer: User | None) -> Query[PostModel]:
    """Engagement ranking off: newest first, with slop still placed per the reader's choice."""
    flags = counted_flags(db)
    return (
        _base_feed_query(db)
        .outerjoin(flags, PostModel.id == flags.c.post_id)
        .order_by(
            *_own_new_posts_first(viewer),
            _slop_key(flags.c.flags, settings).asc(),
            PostModel.unix_timestamp.desc(),
            PostModel.id.desc(),
        )
    )


def _max_in_a_row(settings: dict) -> int:
    raw = settings.get("max_in_a_row", 0)
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        return 0
    return min(raw, MAX_IN_A_ROW)


def _slop_key(flags_column, settings: dict):
    return rank_key(flags_column, slop_ordering(settings), ai_content_setting(settings))


def spaced_page(query: Query[PostModel], offset: int, limit: int) -> tuple[list[PostModel], bool]:
    """One page with bleak posts spaced, carrying on from the page before (app/safety/bleak.py)."""
    posts, has_more = paginate(query, offset, limit)
    return space_page(posts, *_earlier_pages(query, offset, limit)), has_more


def _earlier_pages(
    query: Query[PostModel], offset: int, limit: int
) -> tuple[list[list[PostModel]], bool]:
    if offset % limit:  # the page size changed: earlier edges unknown (see pages_before)
        return [], False
    start = max(0, offset - LOOKBACK_PAGES * limit)
    earlier = query.offset(start).limit(offset - start).all() if offset else []
    return [earlier[i : i + limit] for i in range(0, len(earlier), limit)], start == 0


def _earlier_ranked_pages(
    query: Query[PostModel], offset: int, limit: int
) -> tuple[list[list[PostModel]], bool]:
    if offset % limit:  # the page size changed: earlier edges unknown (see pages_before)
        return [], False
    start = max(0, offset - LOOKBACK_PAGES * limit)
    earlier = paginate_ranked(query, start, offset - start)[0] if offset else []
    return [earlier[i : i + limit] for i in range(0, len(earlier), limit)], start == 0


def visible_to(query: Query[PostModel], viewer: User | None, db: Session) -> Query[PostModel]:
    """What every ranked feed leaves out: drafts, blackpill posts (unless an adult
    chose them), and per the viewer's settings their slop-marked posts, AI posts,
    blocked topics and reacted-to posts."""
    settings = reader_settings(viewer)
    return filter_posts(
        apply_ai_setting(
            hide_blackpill(
                _exclude_slopped_query(_exclude_drafts_query(query), viewer, db), viewer
            ),
            ai_content_setting(settings),
        ),
        Tailoring.from_settings(settings),
        viewer,
        db,
    )


def paginate_ranked(
    query: Query[PostModel], offset: int, limit: int
) -> tuple[list[PostModel], bool]:
    """One page of a scored feed, ranking ids before loading whole posts.

    Sorting by score must look at every candidate post. Sorting whole rows (with
    their joined authors) spills to disk and grew with the number of posts; ranking
    just the ids lets Postgres keep only the top of the list in memory (about 3x
    faster at 200,000 posts). The page's posts are then loaded by id, in that order.
    """
    session = query.session
    ranked = query.statement.with_only_columns(PostModel.id).offset(offset).limit(limit + 1)
    ids = list(session.execute(ranked).scalars())
    page_ids = ids[:limit]
    loaded = {
        post.id: post
        for post in session.query(PostModel)
        .options(joinedload(PostModel.user), joinedload(PostModel.parent_post))
        .filter(PostModel.id.in_(page_ids))
    }
    return [loaded[i] for i in page_ids if i in loaded], len(ids) > limit


def algo_ranked_query(db: Session, viewer: User | None) -> Query[PostModel]:
    """The viewer's algo order (engagement-weighted, or newest first if they turned it off)."""
    settings = reader_settings(viewer)
    if settings.get("engagement_enabled", True):
        return _algo_score_query(db, AlgoWeights.from_settings(settings), settings, viewer)
    return _chronological_query(db, settings, viewer)


def get_algo_posts_formatted(
    db: Session,
    current_user: User | None = None,
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[PostResponse], bool]:
    """Algorithmic feed with configurable weights from user settings.

    With the algorithm off, it is the plain newest-first feed of people the
    reader follows (roadmap Phase 3, "Full control of your feed").
    """
    settings = reader_settings(current_user)
    if current_user is not None and settings.get("no_algorithm"):
        return _no_algorithm_feed(current_user, db, offset, limit)
    candidates = candidate_ids(db, current_user, own_since=_own_new_since(current_user))
    ranked = algo_ranked_query(db, current_user).filter(PostModel.id.in_(candidates))
    ranked_visible = visible_to(ranked, current_user, db)
    posts, has_more = paginate_ranked(ranked_visible, offset, limit)
    diversity = Tailoring.from_settings(settings).diversity

    def arrange(page: list[PostModel]) -> list[PostModel]:
        """The reader's own ordering: their new posts on top, topics mixed, author runs limited."""
        mine = _count_own_new(page, current_user)
        rest = limit_runs(diversify(page[mine:], diversity, db), _max_in_a_row(settings))
        return page[:mine] + rest

    # Safety last: bleak spacing covers the whole page, the reader's own posts
    # included, carrying on from the pages before (replayed the same way).
    before, from_start = _earlier_ranked_pages(ranked_visible, offset, limit)
    ordered = space_page(posts, before, from_start, arrange)
    return build_post_responses(ordered, current_user, db), has_more


def get_trending_posts_formatted(
    db: Session,
    current_user: User | None = None,
    offset: int = 0,
    limit: int = 20,
    now: float | None = None,
) -> tuple[list[PostResponse], bool]:
    """Posts with the most engagement lately, from the Kafka-fed scores (app/engagement/).

    Ranked in Python (the scores decay with time); drafts, replies and the
    viewer's slop-marked posts are filtered out before paging, and slop is
    placed per the viewer's choice (app/posts/slop.py).
    """
    ranked = ranked_post_ids(db, time.time() if now is None else now)
    if not ranked:
        return [], False
    settings = reader_settings(current_user)
    ai_content = ai_content_setting(settings)
    candidates = _base_feed_query(db).filter(PostModel.id.in_(ranked))
    visible = visible_to(candidates, current_user, db).all()
    rank = {post_id: position for position, post_id in enumerate(ranked)}
    keys = rank_keys([post.id for post in visible], slop_ordering(settings), ai_content, db)
    ordered = sorted(visible, key=lambda post: (keys[post.id], rank[post.id]))
    page = space_page(ordered[offset : offset + limit], *pages_before(ordered, offset, limit))
    return build_post_responses(page, current_user, db), len(ordered) > offset + limit


def get_single_post_formatted(
    post_id: int,
    db: Session,
    current_user: User | None = None,
) -> PostResponse | None:
    post = (
        by_active_authors(db.query(PostModel))
        .options(joinedload(PostModel.user), joinedload(PostModel.parent_post))
        .filter(PostModel.id == post_id)
        .first()
    )
    if not post:
        return None
    results = build_post_responses([post], current_user, db)
    return results[0] if results else None


def get_saved_posts_formatted(
    current_user: User,
    db: Session,
    desc: bool = True,
    *,
    later_only: bool = False,
) -> list[PostResponse]:
    query = db.query(PostSave).filter_by(user_id=current_user.id)
    if later_only:
        query = query.filter(PostSave.later.is_(True))
    saved = query.all()
    post_ids = [s.post_id for s in saved]
    if not post_ids:
        return []
    posts = (
        by_active_authors(db.query(PostModel))
        .options(joinedload(PostModel.user), joinedload(PostModel.parent_post))
        .filter(PostModel.id.in_(post_ids))
        .filter(PostModel.is_draft == False)  # noqa: E712
        .order_by(*get_ordered_model(desc))
        .all()
    )
    return build_post_responses(posts, current_user, db, saved_override=True)


def get_user_drafts_formatted(
    current_user: User,
    db: Session,
    desc: bool = True,
) -> list[PostResponse]:
    posts = (
        db.query(PostModel)
        .options(joinedload(PostModel.user), joinedload(PostModel.parent_post))
        .filter(
            PostModel.user_id == current_user.id,
            PostModel.is_draft == True,  # noqa: E712
        )
        .order_by(*get_ordered_model(desc))
        .all()
    )
    return build_post_responses(posts, current_user, db)
