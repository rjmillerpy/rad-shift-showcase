"""Tests for app/learning/excerpts.py."""

import pytest

from app.learning.excerpts import excerpt, live_posts


@pytest.mark.parametrize(
    ("text", "limit", "expected"),
    [
        ("short and sweet", 280, "short and sweet"),
        ("  padded  ", 280, "padded"),
        ("one two three four", 10, "one two…"),
        ("abcdefghijklmnop", 5, "abcde…"),
    ],
)
def test_excerpt_cuts_at_a_word(text, limit, expected):
    assert excerpt(text, limit) == expected


def test_live_posts_skips_drafts_and_unknown_ids(db_session, create_user, create_post):
    author = create_user(username="writer")
    live = create_post(author, text="out there")
    draft = create_post(author, text="not yet", is_draft=True)
    found = live_posts({live.id, draft.id, 999}, db_session)
    assert set(found) == {live.id}
    assert found[live.id][1] == "writer"


def test_live_posts_of_nothing_asks_nothing(db_session):
    assert live_posts(set(), db_session) == {}
