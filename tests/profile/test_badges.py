"""Badges: earned from facts, shown on profiles, never stored."""

import pytest

from app.posts.models import PostModel, PostReaction
from app.profile.badges import (
    BADGES,
    CONVERSATIONALIST_REPLIES,
    MONTH_STREAK_DAYS,
    REACTIONS_FOR_A_BADGE,
    WEEK_STREAK_DAYS,
    Facts,
    earned_badges,
)

NOTHING = Facts(has_posted=False, taking_part_days=set(), replies=0, reactions_received={},
                approved_widgets=0, has_canvas=False, best_friend_streak=0, follower_count=0,
                dunk_mode=False, ratios_won=0)  # fmt: skip


def _ids(**changes):
    return [b["id"] for b in earned_badges(NOTHING.__class__(**{**NOTHING.__dict__, **changes}))]


def test_nothing_done_nothing_earned():
    assert _ids() == []


@pytest.mark.parametrize(
    ("changes", "badge"),
    [
        ({"has_posted": True}, "first_post"),
        ({"taking_part_days": set(range(WEEK_STREAK_DAYS))}, "on_a_roll"),
        ({"taking_part_days": set(range(MONTH_STREAK_DAYS))}, "unstoppable"),
        ({"replies": CONVERSATIONALIST_REPLIES}, "conversationalist"),
        ({"reactions_received": {"helpful": REACTIONS_FOR_A_BADGE}}, "helpful"),
        ({"reactions_received": {"good_sources": REACTIONS_FOR_A_BADGE}}, "well_sourced"),
        ({"reactions_received": {"made_me_think": REACTIONS_FOR_A_BADGE}}, "thought_starter"),
        ({"approved_widgets": 1}, "widget_maker"),
        ({"has_canvas": True}, "page_artist"),
        ({"best_friend_streak": 30}, "best_friends"),
        ({"follower_count": 100}, "followed"),
        ({"dunk_mode": True, "ratios_won": 1}, "ratio"),
    ],
)
def test_each_badge_has_its_threshold(changes, badge):
    assert badge in _ids(**changes)


def test_the_ratio_badge_needs_dunk_mode():
    assert "ratio" not in _ids(ratios_won=3)  # opted out: no badge for a pile-on
    assert "ratio" not in _ids(dunk_mode=True)


def test_one_short_is_not_enough():
    assert "on_a_roll" not in _ids(taking_part_days=set(range(WEEK_STREAK_DAYS - 1)))
    assert "on_a_roll" not in _ids(taking_part_days={0, 2, 4, 6, 8, 10, 12})  # not in a row
    assert "helpful" not in _ids(reactions_received={"helpful": REACTIONS_FOR_A_BADGE - 1})
    assert "conversationalist" not in _ids(replies=CONVERSATIONALIST_REPLIES - 1)


def test_ids_are_unique_and_every_badge_is_described():
    assert len({b.id for b in BADGES}) == len(BADGES)
    assert all(b.emoji and b.name and b.description.endswith(".") for b in BADGES)


def test_a_profile_shows_earned_badges_and_its_streak(client, create_user, db_session):
    import time

    user = create_user(username="ann")
    post = PostModel(user_id=user.id, text="hi", unix_timestamp=int(time.time()), likes=10_000)
    db_session.add(post)
    db_session.commit()
    for i in range(REACTIONS_FOR_A_BADGE):
        fan = create_user(username=f"fan{i}")
        db_session.add(PostReaction(user_id=fan.id, post_id=post.id, kind="helpful"))
    db_session.add(PostReaction(user_id=user.id, post_id=post.id, kind="made_me_think"))
    db_session.commit()
    body = client.get("/profile/ann").json()
    # Likes earn nothing; reactions from others do; your own don't count.
    assert [b["id"] for b in body["badges"]] == ["first_post", "helpful"]
    assert body["badges"][0] == {"id": "first_post", "emoji": "🌱", "name": "First post",
                                 "description": "Posted for the first time."}  # fmt: skip
    # Posting alone isn't taking part; the reaction ann gave today is.
    assert body["streak"] == {"days": 1, "at_risk": False}


def test_an_old_first_post_still_counts(client, create_user, db_session):
    user = create_user(username="old")
    db_session.add(PostModel(user_id=user.id, text="hi", unix_timestamp=1_000))
    db_session.commit()
    body = client.get("/profile/old").json()
    assert [b["id"] for b in body["badges"]] == ["first_post"]
    assert body["streak"] == {"days": 0, "at_risk": False}
