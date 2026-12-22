"""Badges: worked out from what someone has actually done, never stored.

Every badge is a check over the same bounded facts, so a badge appears the
moment it's earned, also counts what happened before badges existed, and
can't be granted by hand or faked. Nothing rewards likes, getting ratioed or
bulk posting: badges mark taking part, saying useful things, making things
and friendship (Thinking-first design). The one for
ratio-ing someone shows only for people who turned Dunk mode on.
Negative badges (Scarlet Letters) come later and work differently: given by
moderators, appealable, expiring.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Query, Session

from app.auth.models import User, followers
from app.posts.models import PostModel, PostReaction
from app.posts.ratio import ratios_won
from app.widgets.models import Widget

from .constants import STREAK_WINDOW_DAYS
from .streaks import longest_run

WEEK_STREAK_DAYS = 7
MONTH_STREAK_DAYS = 30
CONVERSATIONALIST_REPLIES = 50
REACTIONS_FOR_A_BADGE = 10
BEST_FRIENDS_STREAK_DAYS = 30
FOLLOWED_BY = 100
APPROVED = "approved"


@dataclass(frozen=True)
class Facts:
    """Everything the badges look at, gathered once per profile view."""

    has_posted: bool
    taking_part_days: set[int]
    replies: int
    reactions_received: dict[str, int]
    approved_widgets: int
    has_canvas: bool
    best_friend_streak: int
    follower_count: int
    dunk_mode: bool
    ratios_won: int


@dataclass(frozen=True)
class Badge:
    id: str
    emoji: str
    name: str
    description: str
    earned: Callable[[Facts], bool]


BADGES: tuple[Badge, ...] = (
    Badge("first_post", "🌱", "First post", "Posted for the first time.",
          lambda f: f.has_posted),
    Badge("on_a_roll", "🔥", "On a roll",
          f"Replied, reacted or saved something {WEEK_STREAK_DAYS} days in a row.",
          lambda f: longest_run(f.taking_part_days) >= WEEK_STREAK_DAYS),
    Badge("unstoppable", "🌋", "Unstoppable",
          f"Replied, reacted or saved something {MONTH_STREAK_DAYS} days in a row.",
          lambda f: longest_run(f.taking_part_days) >= MONTH_STREAK_DAYS),
    Badge("conversationalist", "💬", "Conversationalist",
          f"Wrote {CONVERSATIONALIST_REPLIES} replies.",
          lambda f: f.replies >= CONVERSATIONALIST_REPLIES),
    Badge("helpful", "🛟", "Helpful", f"People found their posts helpful {REACTIONS_FOR_A_BADGE} times.",
          lambda f: f.reactions_received.get("helpful", 0) >= REACTIONS_FOR_A_BADGE),
    Badge("well_sourced", "📚", "Well sourced",
          f"People said their sources were good {REACTIONS_FOR_A_BADGE} times.",
          lambda f: f.reactions_received.get("good_sources", 0) >= REACTIONS_FOR_A_BADGE),
    Badge("thought_starter", "💡", "Thought starter",
          f"Their posts made people think {REACTIONS_FOR_A_BADGE} times.",
          lambda f: f.reactions_received.get("made_me_think", 0) >= REACTIONS_FOR_A_BADGE),
    Badge("widget_maker", "🧩", "Widget maker", "Has a widget in the store.",
          lambda f: f.approved_widgets > 0),
    Badge("page_artist", "🎨", "Page artist", "Made their own profile page.",
          lambda f: f.has_canvas),
    Badge("best_friends", "🤝", "Best friends",
          f"A {BEST_FRIENDS_STREAK_DAYS}-day streak with a Top Friend.",
          lambda f: f.best_friend_streak >= BEST_FRIENDS_STREAK_DAYS),
    Badge("followed", "📣", "Followed", f"{FOLLOWED_BY} people follow them.",
          lambda f: f.follower_count >= FOLLOWED_BY),
    # Only for people who opted into Dunk mode: ratios are pile-ons otherwise.
    Badge("ratio", "🏀", "Ratio", "A reply that out-liked the post it ratioed.",
          lambda f: f.dunk_mode and f.ratios_won > 0),
)  # fmt: skip


def gather_facts(
    user: User, taking_part_days: set[int], has_canvas: bool, best_friend_streak: int, db: Session
) -> Facts:
    def scalar(query: Query[Any]) -> int:
        return int(query.scalar() or 0)

    mine: Query[Any] = db.query(PostModel.id).filter(
        PostModel.user_id == user.id,
        PostModel.is_draft == False,  # noqa: E712
    )
    return Facts(
        has_posted=db.query(mine.exists()).scalar() is True,
        taking_part_days=taking_part_days,
        replies=scalar(
            db.query(func.count(PostModel.id)).filter(
                PostModel.user_id == user.id,
                PostModel.is_reply == True,  # noqa: E712
                PostModel.is_draft == False,  # noqa: E712
            )
        ),
        reactions_received={
            str(kind): int(n)
            for kind, n in db.query(PostReaction.kind, func.count(PostReaction.id))
            .join(PostModel, PostModel.id == PostReaction.post_id)
            .filter(PostModel.user_id == user.id, PostReaction.user_id != user.id)
            .group_by(PostReaction.kind)
            .all()
        },
        approved_widgets=scalar(
            db.query(func.count(Widget.id)).filter(
                Widget.author_id == user.id, Widget.status == APPROVED
            )
        ),
        has_canvas=has_canvas,
        best_friend_streak=best_friend_streak,
        follower_count=scalar(
            db.query(func.count()).select_from(followers).filter(followers.c.followed_id == user.id)
        ),
        dunk_mode=bool(user.dunk_mode),
        ratios_won=(
            len(ratios_won(int(user.id), db, int(time.time()), STREAK_WINDOW_DAYS, 1))
            if user.dunk_mode
            else 0
        ),
    )


def earned_badges(facts: Facts) -> list[dict]:
    """The badges these facts earn, in catalogue order, as shown on a profile."""
    return [
        {"id": b.id, "emoji": b.emoji, "name": b.name, "description": b.description}
        for b in BADGES
        if b.earned(facts)
    ]
