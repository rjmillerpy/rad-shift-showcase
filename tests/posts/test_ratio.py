"""Ratios and dunks, at their thresholds."""

import pytest

from app.posts.constants import MAX_DUNKS_AT_ONCE, MAX_DUNKS_REMEMBERED, RATIO_MIN_REPLIES
from app.posts.models import PostModel
from app.posts.ratio import (
    RATIOED,
    YOU_RATIOED,
    is_ratioed,
    mark_dunks_seen,
    pending_dunks,
    ratioed_posts,
    ratios_won,
)

NOW = 2_000_000_000
DAY = 86_400


@pytest.mark.parametrize(
    ("likes", "replies", "ratioed"),
    [
        (0, RATIO_MIN_REPLIES, True),
        (0, RATIO_MIN_REPLIES - 1, False),  # too few replies, however few likes
        (RATIO_MIN_REPLIES, RATIO_MIN_REPLIES, False),  # replies must outnumber likes
        (RATIO_MIN_REPLIES, RATIO_MIN_REPLIES + 1, True),
    ],
)
def test_is_ratioed(likes, replies, ratioed):
    assert is_ratioed(likes, replies) is ratioed


@pytest.fixture()
def people(create_user):
    return [create_user(username=n) for n in ("ann", "ben", "cat")]


def _post(db, user, likes=0, parent=None, when=NOW - 3600, draft=False):
    post = PostModel(user_id=user.id, text=f"by {user.username}", unix_timestamp=when, likes=likes,
                     is_reply=parent is not None, parent_post_id=parent.id if parent else None,
                     is_draft=draft)  # fmt: skip
    db.add(post)
    db.commit()
    return post


def _thread(db, author, repliers, likes, replies, best_reply_likes=0, **kw):
    """A post by `author` with `replies` replies; the first reply has `best_reply_likes`."""
    post = _post(db, author, likes=likes, **kw)
    for i in range(replies):
        _post(db, repliers[i % len(repliers)], likes=best_reply_likes if i == 0 else 0, parent=post)
    return post


class TestRatioedPosts:
    def test_finds_only_ratioed_posts_of_the_user(self, people, db_session):
        ann, ben, cat = people
        hit = _thread(db_session, ann, [ben, cat], likes=3, replies=RATIO_MIN_REPLIES)
        _thread(db_session, ann, [ben], likes=0, replies=RATIO_MIN_REPLIES - 1)
        _thread(db_session, ann, [ben], likes=RATIO_MIN_REPLIES, replies=RATIO_MIN_REPLIES)
        _thread(db_session, ben, [ann], likes=0, replies=RATIO_MIN_REPLIES)  # someone else's
        assert [r.id for r in ratioed_posts(ann.id, db_session, NOW, 30, 10)] == [hit.id]

    def test_drafts_and_old_posts_dont_count(self, people, db_session):
        ann, ben, _ = people
        _thread(db_session, ann, [ben], likes=0, replies=RATIO_MIN_REPLIES, when=NOW - 40 * DAY)
        post = _post(db_session, ann)
        for _ in range(RATIO_MIN_REPLIES):
            _post(db_session, ben, parent=post, draft=True)
        assert ratioed_posts(ann.id, db_session, NOW, 30, 10) == []


class TestRatiosWon:
    def test_your_reply_must_out_like_the_post(self, people, db_session):
        ann, ben, cat = people
        won = _thread(
            db_session, ann, [ben, cat], likes=4, replies=RATIO_MIN_REPLIES, best_reply_likes=5
        )
        _thread(db_session, ann, [ben, cat], likes=4, replies=RATIO_MIN_REPLIES, best_reply_likes=4)
        rows = ratios_won(ben.id, db_session, NOW, 30, 10)
        assert [(r.post_id, r.post_author) for r in rows] == [(won.id, "ann")]

    def test_only_on_a_ratioed_post_and_not_your_own(self, people, db_session):
        ann, ben, _ = people
        _thread(db_session, ann, [ben], likes=0, replies=RATIO_MIN_REPLIES - 1, best_reply_likes=50)
        _thread(db_session, ben, [ben], likes=0, replies=RATIO_MIN_REPLIES, best_reply_likes=50)
        assert ratios_won(ben.id, db_session, NOW, 30, 10) == []


class TestDunks:
    def test_nothing_with_dunk_mode_off(self, people, db_session):
        ann, ben, _ = people
        _thread(db_session, ann, [ben], likes=0, replies=RATIO_MIN_REPLIES)
        assert pending_dunks(ann, db_session, now=NOW) == []

    def test_both_kinds_then_each_only_once(self, people, db_session):
        ann, ben, cat = people
        ann.dunk_mode = ben.dunk_mode = True
        post = _thread(
            db_session, ann, [ben, cat], likes=1, replies=RATIO_MIN_REPLIES, best_reply_likes=9
        )
        (got,) = pending_dunks(ann, db_session, now=NOW)
        assert (got["kind"], got["post_id"], got["key"]) == (RATIOED, post.id, f"r:{post.id}")
        (won,) = pending_dunks(ben, db_session, now=NOW)
        assert (won["kind"], won["post_author"], won["post_id"]) == (YOU_RATIOED, "ann", post.id)
        assert won["reply_text"] == "by ben"
        mark_dunks_seen(ann, [got["key"]], db_session)
        assert pending_dunks(ann, db_session, now=NOW) == []

    def test_at_most_a_few_at_once_and_memory_is_capped(self, people, db_session):
        ann, ben, _ = people
        ann.dunk_mode = True
        for _ in range(MAX_DUNKS_AT_ONCE + 2):
            _thread(db_session, ann, [ben], likes=0, replies=RATIO_MIN_REPLIES)
        assert len(pending_dunks(ann, db_session, now=NOW)) == MAX_DUNKS_AT_ONCE
        mark_dunks_seen(ann, [f"r:{i}" for i in range(MAX_DUNKS_REMEMBERED + 50)], db_session)
        assert len(ann.dunks_seen) == MAX_DUNKS_REMEMBERED
        assert ann.dunks_seen[-1] == f"r:{MAX_DUNKS_REMEMBERED + 49}"
