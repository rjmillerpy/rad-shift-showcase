"""Posting and friend streaks, on fixed clocks around UTC midnight."""

import pytest

from app.posts.models import PostLike, PostModel, Repost
from app.profile.constants import SECONDS_PER_DAY, STREAK_WINDOW_DAYS
from app.profile.streaks import (
    Streak,
    current_streak,
    friend_streak,
    longest_run,
    posting_streak,
    utc_day,
)

DAY = SECONDS_PER_DAY
TODAY = 20_000  # a UTC day number
NOON = TODAY * DAY + DAY // 2


def at(day_offset: int, seconds: int = 3600) -> int:
    """A moment on TODAY + day_offset, `seconds` after its UTC midnight."""
    return (TODAY + day_offset) * DAY + seconds


class TestRuns:
    def test_a_day_is_a_utc_day(self):
        assert utc_day(TODAY * DAY) == TODAY
        assert utc_day(TODAY * DAY - 1) == TODAY - 1

    @pytest.mark.parametrize(
        ("days", "expected"),
        [
            (set(), Streak()),
            ({TODAY}, Streak(1)),
            ({TODAY, TODAY - 1, TODAY - 2}, Streak(3)),
            ({TODAY - 1, TODAY - 2}, Streak(2, at_risk=True)),  # today not done yet
            ({TODAY - 2, TODAY - 3}, Streak()),  # a whole day missed
            ({TODAY, TODAY - 2}, Streak(1)),  # a gap breaks it
        ],
    )
    def test_current_streak(self, days, expected):
        assert current_streak(days, TODAY) == expected

    def test_longest_run(self):
        assert longest_run(set()) == 0
        assert longest_run({1, 2, 3, 7, 8, 20}) == 3


@pytest.fixture()
def pair(create_user):
    return create_user(username="ann"), create_user(username="ben")


def _post(db, user, when, parent=None, draft=False):
    post = PostModel(user_id=user.id, text="x", unix_timestamp=when, is_draft=draft,
                     is_reply=parent is not None, parent_post_id=parent.id if parent else None)  # fmt: skip
    db.add(post)
    db.commit()
    return post


class TestPosting:
    def test_days_in_a_row_up_to_today(self, pair, db_session):
        ann, _ = pair
        for offset in (0, -1, -2, -4):
            _post(db_session, ann, at(offset))
        assert posting_streak(ann.id, db_session, now=NOON) == Streak(3)

    def test_at_risk_until_today_is_done(self, pair, db_session):
        ann, _ = pair
        _post(db_session, ann, at(-1, DAY - 1))  # one second before midnight
        assert posting_streak(ann.id, db_session, now=at(0, 1)) == Streak(1, at_risk=True)
        _post(db_session, ann, at(0, 2))
        assert posting_streak(ann.id, db_session, now=at(0, 3)) == Streak(2)

    def test_drafts_and_old_posts_dont_count(self, pair, db_session):
        ann, _ = pair
        _post(db_session, ann, at(0), draft=True)
        _post(db_session, ann, NOON - (STREAK_WINDOW_DAYS + 1) * DAY)
        assert posting_streak(ann.id, db_session, now=NOON) == Streak()


class TestFriends:
    def test_both_must_reach_the_other_each_day(self, pair, db_session):
        ann, ben = pair
        ann_post, ben_post = _post(db_session, ann, at(-10)), _post(db_session, ben, at(-10))
        for offset in (0, -1, -2):
            _post(db_session, ann, at(offset), parent=ben_post)  # ann replies to ben daily
        _post(db_session, ben, at(0), parent=ann_post)
        db_session.add(Repost(user_id=ben.id, original_post_id=ann_post.id, unix_timestamp=at(-1)))
        db_session.commit()
        # Day -2 only ann reached ben: the streak is today and yesterday.
        assert friend_streak(ann.id, ben.id, db_session, now=NOON) == Streak(2)
        assert friend_streak(ben.id, ann.id, db_session, now=NOON) == Streak(2)

    def test_quotes_count_and_likes_dont(self, pair, db_session):
        ann, ben = pair
        ann_post, ben_post = _post(db_session, ann, at(-10)), _post(db_session, ben, at(-10))
        quote = PostModel(user_id=ann.id, text="q", unix_timestamp=at(0),
                          parent_post_id=ben_post.id, is_reply=False)  # fmt: skip
        db_session.add_all([quote, PostLike(user_id=ben.id, post_id=ann_post.id)])
        db_session.commit()
        assert friend_streak(ann.id, ben.id, db_session, now=NOON) == Streak()  # ben only liked
        _post(db_session, ben, at(0), parent=ann_post)
        assert friend_streak(ann.id, ben.id, db_session, now=NOON) == Streak(1)

    def test_replying_to_yourself_is_not_a_friend_streak(self, pair, db_session):
        ann, ben = pair
        ann_post = _post(db_session, ann, at(-10))
        _post(db_session, ann, at(0), parent=ann_post)
        assert friend_streak(ann.id, ben.id, db_session, now=NOON) == Streak()
