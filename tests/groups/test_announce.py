"""Announcement chats (slice 2, stage B): chosen when made, named posters, member
replies only in a thread a poster opens, notifications off, audience shown first."""

import time

import pytest

from app.groups.constants import ANNOUNCE_MAX_MEMBERS, MAX_MEMBERS, MEMBERS_PAGE
from app.groups.models import GroupChat

SPAM = "site:spam"


@pytest.fixture()
def board(world):
    """ann's announcement chat; ben is an admin, cyd and dee are members."""
    made = world.do(
        "ann", "POST", "",
        json={"name": "pier news", "rules": ["Be kind"], "usernames": ["ben", "cyd", "dee"],
              "announce": True},
    )  # fmt: skip
    for name in ("ben", "cyd", "dee"):
        world.accept(name, made["id"])
    world.make_admin("ann", made["id"], "ben")
    return made["id"]


def _me(world, who, chat):
    return world.do(who, "GET", f"/{chat}")


def _post(world, who, chat, text, expect=200, **data):
    return world.say(who, chat, text, expect, **data)


# ── Made on purpose, never by conversion ─────────────────────────────


def test_ordinary_groups_stay_the_default(world):
    chat = world.chat("ann", "ben")
    seen = _me(world, "ben", chat)
    assert seen["kind"] == "group" and seen["i_post"] is False
    assert seen["member_count"] == 2
    world.say("ben", chat, "anyone can post here")


def test_the_creator_starts_as_the_only_poster(world, board):
    assert _me(world, "ann", board)["i_post"] is True
    seen = _me(world, "cyd", board)
    assert seen["kind"] == "announce" and seen["i_post"] is False
    assert [m["username"] for m in seen["members"] if m["poster"]] == ["ann"]


def test_members_start_with_notifications_off(world, board):
    assert _me(world, "cyd", board)["notify"] == "none"
    assert _me(world, "ann", board)["notify"] == "all"


def test_announcement_chats_hold_more_people(world, board, db_session):
    from app.groups.access import member_limit

    chat = db_session.get(GroupChat, board)
    assert member_limit(chat) == ANNOUNCE_MAX_MEMBERS > MAX_MEMBERS


# ── Who posts ────────────────────────────────────────────────────────


def test_only_posters_post_at_the_top_level_and_admins_are_not_posters(world, board):
    _post(world, "ann", board, "the pier opens at 9 on saturday")
    _post(world, "cyd", board, "me too", 403)
    _post(world, "ben", board, "admin note", 403)  # moderating is not posting


def test_the_owner_names_posters_and_takes_it_away_under_a_rule(world, board):
    world.do("ben", "PUT", f"/{board}/posters/cyd", 403, json={"on": True})
    world.do("ann", "PUT", f"/{board}/posters/cyd", json={"on": True})
    _post(world, "cyd", board, "tide tables are up")
    world.do("ann", "PUT", f"/{board}/posters/cyd", 400, json={"on": False})
    world.do("ann", "PUT", f"/{board}/posters/cyd", json={"on": False, "rule": SPAM})
    _post(world, "cyd", board, "again", 403)
    actions = [a["action"] for a in world.do("dee", "GET", f"/{board}/log")["actions"]]
    assert "poster" in actions and "poster_off" in actions


def test_posters_are_only_for_announcement_chats_and_people_in_them(world, board):
    chat = world.chat("ann", "ben")
    world.do("ann", "PUT", f"/{chat}/posters/ben", 400, json={"on": True})
    world.person("eve")
    world.do("ann", "PUT", f"/{board}/posters/eve", 404, json={"on": True})


def test_polls_and_events_are_posts_too(world, board):
    world.do("ann", "PUT", f"/{board}/tools", json={
        "channels": False, "threads": False, "polls_events": True, "pins": True,
    })  # fmt: skip
    soon = int(time.time()) + 86_400
    poll = {"question": "which day?", "options": ["sat", "sun"], "closes_at": soon}
    world.do("cyd", "POST", f"/{board}/polls", 403, json=poll)


def test_no_channels_in_announcement_chats(world, board):
    world.do("ann", "PUT", f"/{board}/tools", 400, json={
        "channels": True, "threads": False, "polls_events": False, "pins": False,
    })  # fmt: skip


# ── Replies in a thread a poster opens ───────────────────────────────


def test_members_reply_only_once_a_poster_opens_the_thread(world, board):
    post = _post(world, "ann", board, "the pier opens at 9 on saturday")
    _post(world, "cyd", board, "is there parking?", 403, thread_of=post)
    world.do("cyd", "PUT", f"/{board}/messages/{post}/thread/open", 403)
    world.do("ann", "PUT", f"/{board}/messages/{post}/thread/open")
    _post(world, "cyd", board, "is there parking?", thread_of=post)
    replies = world.do("dee", "GET", f"/{board}/messages", params={"thread": post})["messages"]
    assert [m["text"] for m in replies] == ["is there parking?"]


def test_admins_still_close_an_open_thread_under_a_rule(world, board):
    post = _post(world, "ann", board, "saturday plans")
    world.do("ann", "PUT", f"/{board}/messages/{post}/thread/open")
    _post(world, "cyd", board, "sounds good", thread_of=post)
    world.do("ben", "PUT", f"/{board}/messages/{post}/thread", json={"rule": SPAM})
    _post(world, "dee", board, "late reply", 403, thread_of=post)


def test_thread_open_is_only_for_announcement_chats(world):
    chat = world.chat("ann", "ben")
    first = world.say("ann", chat, "hi")
    world.do("ann", "PUT", f"/{chat}/messages/{first}/thread/open", 400)


# ── Audience preview and member search ───────────────────────────────


def test_the_audience_preview_counts_people_without_naming_them(world, board):
    world.do("dee", "PUT", f"/{board}/me", json={"show_receipts": False, "notify": "all"})
    seen = world.do("ann", "GET", f"/{board}/audience")
    assert seen == {
        "chat": "pier news", "members": 4, "notified": 1, "author": "ann",  # only dee opted in
        "replies": "in a thread, if you open one",
    }  # fmt: skip
    world.do("cyd", "GET", f"/{board}/audience", 403)


def test_big_chats_list_staff_and_posters_and_search_the_rest(world, board):
    names = world.crowd(board, MEMBERS_PAGE + 5)
    listed = [m["username"] for m in _me(world, "cyd", board)["members"]]
    assert set(listed) == {"ann", "ben", "cyd"}  # owner, admin, me
    assert _me(world, "cyd", board)["member_count"] == 4 + len(names)
    first = world.do("cyd", "GET", f"/{board}/members")
    assert len(first["members"]) == MEMBERS_PAGE and first["next"] is not None
    rest = world.do("cyd", "GET", f"/{board}/members", params={"after": first["next"]})
    assert rest["next"] is None
    assert len(first["members"]) + len(rest["members"]) == 4 + len(names)
    found = world.do("cyd", "GET", f"/{board}/members", params={"q": "M1"})["members"]
    assert found and all(m["username"].startswith("m1") for m in found)
    odd = world.do("cyd", "GET", f"/{board}/members", params={"q": "%"})["members"]
    assert odd == []  # a wildcard is just a character


def test_strangers_cannot_search_a_chat(world, board):
    world.person("eve")
    world.do("eve", "GET", f"/{board}/members", 404)
