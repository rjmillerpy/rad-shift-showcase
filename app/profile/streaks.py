"""Streaks: days in a row, Snapchat style.

* A posting streak counts the UTC days in a row you posted (replies count).
* A friend streak counts the UTC days in a row that you and a friend both
  reached each other: a reply to, quote of, or repost of one of their posts.
  Likes don't count: they're one tap and have no timestamp to put on a day.

A streak is alive until a whole UTC day passes without it, so before you've
done today's part it shows "at risk" (Snapchat's hourglass), never a nag.
Only the last STREAK_WINDOW_DAYS are read, so every query is bounded.
"""

import time
from dataclasses import dataclass
from typing import Any, cast

from sqlalchemy import ColumnElement
from sqlalchemy.orm import Session, aliased

from app.posts.models import PostModel, Repost

from .constants import SECONDS_PER_DAY, STREAK_WINDOW_DAYS


@dataclass(frozen=True)
class Streak:
    days: int = 0
    at_risk: bool = False  # alive, but nothing yet today (UTC)


def utc_day(unix_time: int) -> int:
    return unix_time // SECONDS_PER_DAY


def current_streak(days: set[int], today: int) -> Streak:
    """The run of days ending today, or yesterday if today isn't done yet."""
    end = today if today in days else today - 1
    length = 0
    while end - length in days:
        length += 1
    return Streak(length, at_risk=length > 0 and end != today)


def longest_run(days: set[int]) -> int:
    best = run = 0
    previous: int | None = None
    for day in sorted(days):
        run = run + 1 if previous is not None and day == previous + 1 else 1
        best = max(best, run)
        previous = day
    return best


def _day_of(unix_time_column: Any) -> ColumnElement[int]:
    """A timestamp column as its UTC day, in SQL (integer division)."""
    return cast(ColumnElement[int], unix_time_column // SECONDS_PER_DAY)


def window_start(now: int) -> int:
    return now - STREAK_WINDOW_DAYS * SECONDS_PER_DAY


def _within_window(unix_time_column: Any, now: int) -> ColumnElement[bool]:
    return cast(ColumnElement[bool], unix_time_column >= window_start(now))


def posting_days(user_id: int, db: Session, now: int) -> set[int]:
    """The UTC days the user published something, within the window."""
    day = _day_of(PostModel.unix_timestamp)
    rows = (
        db.query(day)
        .filter(
            PostModel.user_id == user_id,
            PostModel.is_draft == False,  # noqa: E712
            _within_window(PostModel.unix_timestamp, now),
        )
        .distinct()
        .all()
    )
    return {int(row[0]) for row in rows}


def reached_days(actor_id: int, target_id: int, db: Session, now: int) -> set[int]:
    """The UTC days the actor replied to, quoted or reposted one of the target's posts."""
    parent = aliased(PostModel)
    replies = (
        db.query(_day_of(PostModel.unix_timestamp))
        .join(parent, PostModel.parent_post_id == parent.id)
        .filter(
            PostModel.user_id == actor_id,
            parent.user_id == target_id,
            PostModel.is_draft == False,  # noqa: E712
            _within_window(PostModel.unix_timestamp, now),
        )
        .distinct()
    )
    reposts = (
        db.query(_day_of(Repost.unix_timestamp))
        .join(PostModel, Repost.original_post_id == PostModel.id)
        .filter(
            Repost.user_id == actor_id,
            PostModel.user_id == target_id,
            _within_window(Repost.unix_timestamp, now),
        )
        .distinct()
    )
    return {int(row[0]) for row in replies.all()} | {int(row[0]) for row in reposts.all()}


def friend_streak(user_id: int, friend_id: int, db: Session, now: int | None = None) -> Streak:
    moment = int(time.time()) if now is None else now
    both = reached_days(user_id, friend_id, db, moment) & reached_days(
        friend_id, user_id, db, moment
    )
    return current_streak(both, utc_day(moment))


def posting_streak(user_id: int, db: Session, now: int | None = None) -> Streak:
    moment = int(time.time()) if now is None else now
    return current_streak(posting_days(user_id, db, moment), utc_day(moment))
