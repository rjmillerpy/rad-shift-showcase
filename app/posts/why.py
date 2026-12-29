"""Why am I seeing this: what placed a post in your algo feed, in plain words.

Roadmap Phase 3, "Full control of your feed" (owner decided 2026-12-28): every
post's "why am I seeing this" names the settings that placed it. The reasons
come from the same settings and signals the ranking uses (app/posts/tailoring.py),
so nothing is hidden: there are no other boosts.
"""

import typing

from sqlalchemy.orm import Session

from app.auth.models import User, followers

from .feeds import AlgoWeights
from .models import PostModel, PostTopic
from .tailoring import FOLLOWED_BOOST, PREFERRED_BOOST, Tailoring, interests_of, reader_settings

# Reactions at which "lots of people reacted" is worth saying.
POPULAR_AT = 20
# A learned interest this strong (1 = your top topic) is worth naming.
NAMED_INTEREST = 0.3


def _size(value: float, default: float) -> str:
    if value == default:
        return ""
    return " (boosted less than usual)" if value < default else " (boosted more than usual)"


def reasons(post: PostModel, viewer: User | None, db: Session) -> list[str]:
    """Each thing that lifted this post for this reader, most personal first."""
    if viewer is None:
        return ["you're signed out, so everyone sees the same order: popular and recent first"]
    settings = reader_settings(viewer)
    tailoring = Tailoring.from_settings(settings)
    if tailoring.no_algorithm:
        return ["you turned the algorithm off: newest first from people you follow"]
    if post.user_id == viewer.id:
        return ["it's your own post"]
    out: list[str] = []
    topics = {topic for (topic,) in db.query(PostTopic.topic).filter(PostTopic.post_id == post.id)}
    follows = db.query(followers).filter(
        followers.c.follower_id == viewer.id, followers.c.followed_id == post.user_id
    )
    if tailoring.followed_boost and tailoring.followed_strength and follows.first():
        size = _size(tailoring.followed_strength, FOLLOWED_BOOST)
        out.append(f"you follow @{post.user.username}{size}")
    preferred = sorted(topics & set(tailoring.preferred))
    if preferred and tailoring.preferred_boost:
        size = _size(tailoring.preferred_boost, PREFERRED_BOOST)
        out.append(f'it\'s about {", ".join(preferred)}, set to "more" in your topics{size}')
    if tailoring.interest and tailoring.interest_boost:
        learned = interests_of(viewer, db)
        strong = sorted(t for t in topics if learned.get(t, 0) >= NAMED_INTEREST)
        if strong and tailoring.list_mode == "frozen":
            out.append(f"{', '.join(strong)} is in the topic list you froze")
        elif strong:
            out.append(f"you've reacted to a lot of posts about {', '.join(strong)} lately")
    reactions = _counted_reactions(post, settings)
    if reactions >= POPULAR_AT:
        out.append(f"{reactions} reactions so far, and your weights count them")
    if tailoring.randomness:
        out.append("you chose a little randomness, which shuffles the order a bit each day")
    less = sorted(topics & set(tailoring.less))
    if less:
        out.append(
            f"it's about {', '.join(less)}, set to \"less\" in your topics, so it's pushed down"
        )
    if not out:
        out.append("it's recent, and nothing in your settings pushed it down")
    return out


def _counted_reactions(post: PostModel, settings: dict) -> int:
    """Reactions of the kinds this reader's weights count (none with engagement off)."""
    if not settings.get("engagement_enabled", True):
        return 0
    w = AlgoWeights.from_settings(settings)
    weighted = {"likes": w.like, "reposts": w.repost, "shares": w.share, "laughs": w.laugh,
                "saves": w.save}  # fmt: skip
    return sum(
        typing.cast(int, getattr(post, kind) or 0)
        for kind, weight in weighted.items()
        if weight > 0
    )
