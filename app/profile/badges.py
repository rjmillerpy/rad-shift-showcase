"""Badges: worked out from what someone has actually done, never stored.

Every badge is a check over the same bounded facts, so a badge appears the
moment it's earned, also counts what happened before badges existed, and
can't be granted by hand or faked. Nothing rewards getting ratioed or bulk
posting: badges mark taking part, making things and friendship. The one for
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
from app.posts.models import PostModel
from app.posts.ratio import ratios_won
from app.widgets.models import Widget

from .constants import STREAK_WINDOW_DAYS
from .streaks import longest_run

WEEK_STREAK_DAYS = 7
MONTH_STREAK_DAYS = 30
CONVERSATIONALIST_REPLIES = 50
CROWD_PLEASER_LIKES = 100
BEST_FRIENDS_STREAK_DAYS = 30
FOLLOWED_BY = 100
APPROVED = "approved"


@dataclass(frozen=True)
class Facts:
    """Everything the badges look at, gathered once per profile view."""

    has_posted: bool
    posting_days: set[int]
    replies: int
    most_likes: int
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
    Badge("on_a_roll", "🔥", "On a roll", f"Posted {WEEK_STREAK_DAYS} days in a row.",
          lambda f: longest_run(f.posting_days) >= WEEK_STREAK_DAYS),
    Badge("unstoppable", "🌋", "Unstoppable", f"Posted {MONTH_STREAK_DAYS} days in a row.",
          lambda f: longest_run(f.posting_days) >= MONTH_STREAK_DAYS),
    Badge("conversationalist", "💬", "Conversationalist",
          f"Wrote {CONVERSATIONALIST_REPLIES} replies.",
          lambda f: f.replies >= CONVERSATIONALIST_REPLIES),
    Badge("crowd_pleaser", "⭐", "Crowd pleaser", f"A post with {CROWD_PLEASER_LIKES} likes.",
          lambda f: f.most_likes >= CROWD_PLEASER_LIKES),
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
    user: User, posting_days: set[int], has_canvas: bool, best_friend_streak: int, db: Session
) -> Facts:
    def scalar(query: Query[Any]) -> int:
        return int(query.scalar() or 0)

    mine: Query[Any] = db.query(PostModel.id).filter(
        PostModel.user_id == user.id,
        PostModel.is_draft == False,  # noqa: E712
    )
    return Facts(
        has_posted=bool(posting_days) or db.query(mine.exists()).scalar() is True,
        posting_days=posting_days,
        replies=scalar(
            db.query(func.count(PostModel.id)).filter(
                PostModel.user_id == user.id,
                PostModel.is_reply == True,  # noqa: E712
                PostModel.is_draft == False,  # noqa: E712
            )
        ),
        most_likes=scalar(db.query(func.max(PostModel.likes)).filter(PostModel.user_id == user.id)),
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
