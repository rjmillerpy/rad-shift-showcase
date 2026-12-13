"""Follow / unfollow domain service."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.models import User, followers
from app.notifications.service import notify


def is_following(follower_id: int, followed_id: int, db: Session) -> bool:
    """True if `follower_id` currently follows `followed_id`."""
    row = db.execute(
        select(followers).where(
            followers.c.follower_id == follower_id,
            followers.c.followed_id == followed_id,
        )
    ).first()
    return row is not None


def follow_user(current_user: User, user_to_follow: User, db: Session) -> None:
    """Add `user_to_follow` to `current_user.followed` and persist."""
    current_user.followed.append(user_to_follow)
    notify(db, int(user_to_follow.id), current_user, "follow")
    db.commit()


def unfollow_user(current_user: User, user_to_unfollow: User, db: Session) -> None:
    """Remove `user_to_unfollow` from `current_user.followed` and persist."""
    current_user.followed.remove(user_to_unfollow)
    db.commit()


# The most a "people I follow" lookup returns (the Top Friends picker searches by name).
FOLLOWING_PAGE_LIMIT = 50


def list_followed(user: User, name_prefix: str, db: Session) -> tuple[list[dict], bool]:
    """People the user follows whose name starts with the prefix, A to Z; (users, has_more)."""
    escaped = name_prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    rows: list[Any] = (
        db.query(User.username, User.profile_picture_url)
        .join(followers, followers.c.followed_id == User.id)
        .filter(
            followers.c.follower_id == user.id,
            User.is_banned == False,  # noqa: E712
            User.username.ilike(f"{escaped}%", escape="\\"),
        )
        .order_by(func.lower(User.username))
        .limit(FOLLOWING_PAGE_LIMIT + 1)
        .all()
    )
    users = [{"username": r.username, "profile_picture_url": r.profile_picture_url} for r in rows]
    return users[:FOLLOWING_PAGE_LIMIT], len(users) > FOLLOWING_PAGE_LIMIT
