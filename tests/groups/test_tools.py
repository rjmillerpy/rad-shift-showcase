"""Chat tools (slice 2): off until an admin opts in; channels, threads, slow mode, pins."""

import pytest

from app.groups.constants import MAX_PINS
from app.groups.models import GroupMessage

SPAM = {"rule": "site:spam"}
ALL_ON = {"channels": True, "threads": True, "polls_events": False, "pins": True}


@pytest.fixture()
def chat(world):
    made = world.chat("ann", "ben", "cyd", rules=["Stay on topic"])
    world.make_admin("ann", made, "ben")
    return made


@pytest.fixture()
def tooled(world, chat):
    world.do("ann", "PUT", f"/{chat}/tools", json=ALL_ON)
    return chat


def _log(world, chat):
    return [a["action"] for a in world.do("cyd", "GET", f"/{chat}/log")["actions"]]


def _page(world, chat, who="cyd", **params):
    return world.do(who, "GET", f"/{chat}/messages", params=params)["messages"]


def _texts(rows):
    return [m["text"] for m in rows if m["kind"] != "system"]


def _channel(world, chat, name="walks"):
    return world.do("ann", "POST", f"/{chat}/channels", json={"name": name})["id"]


# ── Small chats stay as they were ────────────────────────────────────


def test_every_tool_starts_off_and_nothing_works_until_turned_on(world, chat):
    seen = world.do("cyd", "GET", f"/{chat}/tools")
    assert seen["tools"] == {
        "channels": False,
        "threads": False,
        "polls_events": False,
        "pins": False,
        "widgets": False,
        "games": False,
        "widgets_open": False,
    }
    assert seen["channels"] == [] and seen["slow_modes"] == [] and seen["main_pins"] == 0
    first = world.say("cyd", chat, "hi")
    world.do("ann", "POST", f"/{chat}/channels", 403, json={"name": "walks"})
    world.say("ben", chat, "in a thread", 403, thread_of=first)
    world.do("ann", "PUT", f"/{chat}/messages/{first}/pin", 403, json={"on": True})
    assert _page(world, chat)[-1]["thread"] is None


def test_only_admins_turn_tools_on_and_it_is_logged(world, chat):
    world.do("cyd", "PUT", f"/{chat}/tools", 403, json=ALL_ON)
    world.do("ben", "PUT", f"/{chat}/tools", json=ALL_ON)
    assert world.do("cyd", "GET", f"/{chat}/tools")["tools"]["threads"] is True
    assert "tools" in _log(world, chat)


# ── Channels ─────────────────────────────────────────────────────────


def test_channel_messages_stay_out_of_main_chat(world, tooled):
    walks = _channel(world, tooled)
    world.say("cyd", tooled, "main thing")
    world.say("cyd", tooled, "where shall we walk", channel_id=walks)
    assert _texts(_page(world, tooled)) == ["main thing"]
    assert _texts(_page(world, tooled, channel=walks)) == ["where shall we walk"]
    assert _page(world, tooled, channel=walks)[0]["channel_id"] == walks


def test_members_cant_make_channels_and_names_are_unique(world, tooled):
    world.do("cyd", "POST", f"/{tooled}/channels", 403, json={"name": "mine"})
    _channel(world, tooled, "Walks")
    world.do("ann", "POST", f"/{tooled}/channels", 409, json={"name": "#walks"})
    world.do("ann", "POST", f"/{tooled}/channels", 400, json={"name": "main chat"})
    assert [c["name"] for c in world.do("cyd", "GET", f"/{tooled}/tools")["channels"]] == ["walks"]


def test_an_archived_channel_is_read_only_kept_and_restorable(world, tooled):
    walks = _channel(world, tooled)
    world.say("cyd", tooled, "before", channel_id=walks)
    world.do("ann", "PUT", f"/{tooled}/channels/{walks}/archive", json={"archived": True})
    world.say("cyd", tooled, "after", 403, channel_id=walks)
    assert _texts(_page(world, tooled, channel=walks)) == ["before"]
    world.do("ann", "PUT", f"/{tooled}/tools", json={**ALL_ON, "channels": False})
    world.do("ann", "PUT", f"/{tooled}/tools", json=ALL_ON)
    world.do("ann", "PUT", f"/{tooled}/channels/{walks}/archive", json={"archived": False})
    world.say("cyd", tooled, "after", channel_id=walks)
    assert {"add_channel", "archive_channel", "restore_channel"} <= set(_log(world, tooled))


def test_channels_cant_be_switched_off_while_any_is_open(world, tooled):
    _channel(world, tooled)
    world.do("ann", "PUT", f"/{tooled}/tools", 400, json={**ALL_ON, "channels": False})


def test_renaming_keeps_the_messages(world, tooled):
    walks = _channel(world, tooled)
    world.say("cyd", tooled, "hello", channel_id=walks)
    world.do("ann", "PUT", f"/{tooled}/channels/{walks}", json={"name": "rambles"})
    assert world.do("cyd", "GET", f"/{tooled}/tools")["channels"][0]["name"] == "rambles"
    assert _texts(_page(world, tooled, channel=walks)) == ["hello"]


def test_a_channel_from_another_chat_is_not_found(world, tooled):
    other = world.chat("ben", "cyd")
    world.do("ben", "PUT", f"/{other}/tools", json=ALL_ON)
    theirs = world.do("ben", "POST", f"/{other}/channels", json={"name": "x"})["id"]
    world.say("cyd", tooled, "sneaky", 404, channel_id=theirs)


# ── Threads ──────────────────────────────────────────────────────────


def test_a_thread_starts_with_its_first_reply_and_stays_beside_main_chat(world, tooled):
    root = world.say("cyd", tooled, "which route?")
    world.say("ben", tooled, "the river", thread_of=root)
    world.say("ann", tooled, "the hill", thread_of=root)
    main = _page(world, tooled)
    assert _texts(main) == ["which route?"]
    assert main[-1]["thread"]["replies"] == 2 and main[-1]["thread"]["closed"] is False
    inside = _page(world, tooled, thread=root)
    assert _texts(inside) == ["the river", "the hill"]
    assert all(m["thread_of"] == root for m in inside)


def test_threads_are_one_level_deep(world, tooled):
    root = world.say("cyd", tooled, "q")
    reply = world.say("ben", tooled, "a", thread_of=root)
    world.say("ann", tooled, "deeper", 404, thread_of=reply)
    world.do("cyd", "GET", f"/{tooled}/messages", 404, params={"thread": reply})


def test_a_thread_reply_lives_in_its_roots_channel(world, tooled):
    walks = _channel(world, tooled)
    root = world.say("cyd", tooled, "q", channel_id=walks)
    world.say("ben", tooled, "a", thread_of=root, channel_id=0)
    reply = _page(world, tooled, thread=root)[0]
    assert reply["channel_id"] == walks


def test_a_quote_cant_pull_another_conversation_into_a_thread(world, tooled):
    root = world.say("cyd", tooled, "q")
    elsewhere = world.say("ann", tooled, "unrelated")
    world.say("ben", tooled, "a", thread_of=root, reply_to=elsewhere)
    assert _page(world, tooled, thread=root)[0]["reply_to"] is None


def test_a_closed_thread_stays_readable_names_its_rule_and_can_reopen(world, tooled):
    root = world.say("cyd", tooled, "q")
    world.say("ben", tooled, "a", thread_of=root)
    world.do("cyd", "PUT", f"/{tooled}/messages/{root}/thread", 403, json=SPAM)
    world.do("ann", "PUT", f"/{tooled}/messages/{root}/thread", json=SPAM)
    world.say("cyd", tooled, "more", 403, thread_of=root)
    assert _texts(_page(world, tooled, thread=root)) == ["a"]
    thread = _page(world, tooled)[-1]["thread"]
    assert thread["closed"] is True and "spam" in thread["closed_rule"].lower()
    world.do("ann", "PUT", f"/{tooled}/messages/{root}/thread", json={"rule": None})
    world.say("cyd", tooled, "more", thread_of=root)
    assert {"close_thread", "reopen_thread"} <= set(_log(world, tooled))


def test_replies_survive_a_deleted_root(world, tooled):
    root = world.say("cyd", tooled, "q")
    world.say("ben", tooled, "a", thread_of=root)
    world.do("cyd", "DELETE", f"/{tooled}/messages/{root}")
    assert _page(world, tooled)[-1]["state"] == "deleted"
    assert _texts(_page(world, tooled, thread=root)) == ["a"]


# ── Slow mode ────────────────────────────────────────────────────────


def _age(world, chat, seconds):
    """Pretend everything in the chat was said `seconds` earlier."""
    for m in world.db.query(GroupMessage).filter_by(chat_id=chat).all():
        m.created_at -= seconds
    world.db.commit()


def test_slow_mode_holds_everyone_equally_admins_too(world, chat):
    world.do("cyd", "PUT", f"/{chat}/channels/0/slow", 403, json={"seconds": 30, **SPAM})
    world.do("ann", "PUT", f"/{chat}/channels/0/slow", 400, json={"seconds": 30})  # no rule
    world.do("ann", "PUT", f"/{chat}/channels/0/slow", json={"seconds": 30, **SPAM})
    for who in ("cyd", "ann"):
        world.say(who, chat, "one")
        refused = world.client.post(
            f"/groups/{chat}/messages", data={"text": "two"}, headers=world.heads[who]
        )
        assert refused.status_code == 429 and int(refused.headers["X-Next-Send-At"]) > 0
    _age(world, chat, 31)
    world.say("cyd", chat, "two")
    slow = world.do("cyd", "GET", f"/{chat}/tools")["slow_modes"][0]
    assert slow["seconds"] == 30 and slow["until"] is not None and slow["my_next_send_at"]
    assert "slow_mode" in _log(world, chat)


def test_slow_mode_in_one_channel_leaves_the_rest_alone_and_covers_its_threads(world, tooled):
    walks = _channel(world, tooled)
    world.do("ann", "PUT", f"/{tooled}/channels/{walks}/slow", json={"seconds": 120, **SPAM})
    root = world.say("cyd", tooled, "q", channel_id=walks)
    world.say("cyd", tooled, "in main, fine")
    world.say("cyd", tooled, "in the thread", 429, thread_of=root)
    world.say("cyd", tooled, "again", 429, channel_id=walks)


def test_slow_mode_ends_by_itself_and_can_be_turned_off(world, chat):
    world.do("ann", "PUT", f"/{chat}/channels/0/slow", json={"seconds": 300, "hours": 1, **SPAM})
    world.say("cyd", chat, "one")
    world.say("cyd", chat, "two", 429)
    world.do("ann", "PUT", f"/{chat}/channels/0/slow", json={"seconds": 0})
    world.say("cyd", chat, "two")
    assert world.do("cyd", "GET", f"/{chat}/tools")["slow_modes"] == []
    assert "slow_mode_off" in _log(world, chat)


# ── Pins ─────────────────────────────────────────────────────────────


def test_admins_pin_up_to_five_per_channel_and_unpin(world, tooled):
    ids = [world.say("cyd", tooled, f"m{i}") for i in range(MAX_PINS + 1)]
    world.do("cyd", "PUT", f"/{tooled}/messages/{ids[0]}/pin", 403, json={"on": True})
    for i in ids[:MAX_PINS]:
        world.do("ann", "PUT", f"/{tooled}/messages/{i}/pin", json={"on": True})
    world.do("ann", "PUT", f"/{tooled}/messages/{ids[-1]}/pin", 409, json={"on": True})
    walks = _channel(world, tooled)
    elsewhere = world.say("cyd", tooled, "in walks", channel_id=walks)
    world.do("ann", "PUT", f"/{tooled}/messages/{elsewhere}/pin", json={"on": True})
    world.do("ann", "PUT", f"/{tooled}/messages/{ids[0]}/pin", json={"on": False})
    world.do("ann", "PUT", f"/{tooled}/messages/{ids[-1]}/pin", json={"on": True})
    assert len(world.do("cyd", "GET", f"/{tooled}/pins")["messages"]) == MAX_PINS
    pins = world.do("cyd", "GET", f"/{tooled}/pins", params={"channel": walks})["messages"]
    assert [m["text"] for m in pins] == ["in walks"]
    assert {"pin", "unpin"} <= set(_log(world, tooled))


def test_a_deleted_or_removed_message_drops_out_of_the_pins(world, tooled):
    one = world.say("cyd", tooled, "one")
    two = world.say("cyd", tooled, "two")
    for m in (one, two):
        world.do("ann", "PUT", f"/{tooled}/messages/{m}/pin", json={"on": True})
    world.do("cyd", "DELETE", f"/{tooled}/messages/{one}")
    world.do("ann", "POST", f"/{tooled}/messages/{two}/remove", json=SPAM)
    assert world.do("cyd", "GET", f"/{tooled}/pins")["messages"] == []
    assert world.do("cyd", "GET", f"/{tooled}/tools")["main_pins"] == 0


def test_a_deleted_message_cant_be_pinned(world, tooled):
    gone = world.say("cyd", tooled, "oops")
    world.do("cyd", "DELETE", f"/{tooled}/messages/{gone}")
    world.do("ann", "PUT", f"/{tooled}/messages/{gone}/pin", 404, json={"on": True})
