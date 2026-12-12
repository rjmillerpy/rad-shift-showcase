"""Top Friends: up to eight people you follow, shown in order on your profile.

Only people you follow can be picked, so nobody can pin a stranger to their
page. The ids are stored as a list on the user; reading them skips anyone
you've since unfollowed and anyone banned, so an unfollow or a ban takes
them off without a second write.
"""

from typing import Any

from sqlalchemy.orm import Session

from app.auth.models import User, followers

from .constants import MAX_TOP_FRIENDS
from .streaks import friend_streak


class TopFriendsError(ValueError):
    """The chosen list can't be saved; the message says why, for the user."""


def top_friends_of(user: User, db: Session) -> list[dict]:
    """The user's Top Friends, in their order: username, picture and your streak together."""
    saved: list[Any] = user.top_friend_ids or []  # type: ignore[assignment]
    stored = [friend_id for friend_id in saved if isinstance(friend_id, int)]
    if not stored:
        return []
    rows: list[Any] = (
        db.query(User.id, User.username, User.profile_picture_url)
        .join(followers, followers.c.followed_id == User.id)
        .filter(
            followers.c.follower_id == user.id,
            User.id.in_(stored[:MAX_TOP_FRIENDS]),
            User.is_banned == False,  # noqa: E712
        )
        .all()
    )
    by_id = {row.id: row for row in rows}
    friends = []
    for friend_id in stored:
        if friend_id not in by_id:
            continue
        streak = friend_streak(int(user.id), friend_id, db)
        friends.append(
            {
                "username": by_id[friend_id].username,
                "profile_picture_url": by_id[friend_id].profile_picture_url,
                "streak_days": streak.days,
                "streak_at_risk": streak.at_risk,
            }
        )
    return friends


def set_top_friends(user: User, usernames: list[str], db: Session) -> list[dict]:
    """Save the list in the given order; raises TopFriendsError naming any problem."""
    if len(set(usernames)) != len(usernames):
        raise TopFriendsError("Each friend can only be listed once")
    if user.username in usernames:
        raise TopFriendsError("You can't be your own Top Friend")
    rows: list[Any] = (
        db.query(User.id, User.username)
        .join(followers, followers.c.followed_id == User.id)
        .filter(
            followers.c.follower_id == user.id,
            User.username.in_(usernames),
            User.is_banned == False,  # noqa: E712
        )
        .all()
    )
    ids_by_name = {row.username: row.id for row in rows}
    not_followed = [name for name in usernames if name not in ids_by_name]
    if not_followed:
        raise TopFriendsError("Top Friends must be people you follow: " + ", ".join(not_followed))
    user.top_friend_ids = [ids_by_name[name] for name in usernames]
    db.commit()
    return top_friends_of(user, db)
