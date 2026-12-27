"""Slice 3A: shared widgets, one letter over, and the catch-up digest."""

import time

import pytest

from app.groups.constants import CATCH_UP_FROM, MAX_WIDGETS
from app.groups.models import GroupMember, GroupMessage

ON = {"widgets": True, "games": True}


@pytest.fixture()
def chat(world):
    made = world.chat("ann", "ben", "cyd")
    world.do("ann", "PUT", f"/{made}/tools", json=ON)
    return made


def _messages(world, chat, who="ben"):
    return world.do(who, "GET", f"/{chat}/messages")["messages"]


def _tools(world, chat):
    return world.do("ann", "GET", f"/{chat}/tools")["tools"]


# ── Tools ────────────────────────────────────────────────────────────


def test_tools_left_out_keep_their_setting(world, chat):
    world.do("ann", "PUT", f"/{chat}/tools", json={"pins": True})
    assert _tools(world, chat) | {} == {
        "channels": False, "threads": False, "polls_events": False, "pins": True,
        "widgets": True, "games": True, "widgets_open": False,
    }  # fmt: skip
    # An older client sending only the slice 2 switches can't turn the new ones off.
    world.do("ann", "PUT", f"/{chat}/tools", json={"channels": False, "threads": False, "polls_events": False, "pins": False})  # fmt: skip
    assert _tools(world, chat)["widgets"] is True


def test_the_new_tools_start_off(world):
    chat = world.chat("ann", "ben")
    world.do("ann", "GET", f"/{chat}/widgets", 403)
    world.do("ann", "POST", f"/{chat}/games", 403, json={"partner": "ben", "word": "cold"})


# ── Widgets ──────────────────────────────────────────────────────────


def _list(world, chat, who="ann", name="saturday supplies"):
    return world.do(who, "POST", f"/{chat}/widgets", json={"kind": "list", "name": name})


def _edit(world, chat, widget, who="ben", expect=200, **op):
    return world.do(who, "POST", f"/{chat}/widgets/{widget}/edit", expect, json=op)


def test_owners_and_admins_add_widgets_unless_the_chat_opens_it_up(world, chat):
    world.do("ben", "POST", f"/{chat}/widgets", 403, json={"kind": "note", "name": "plans"})
    world.make_admin("ann", chat, "ben")
    _list(world, chat, who="ben")
    world.do("ann", "PUT", f"/{chat}/tools", json={"widgets_open": True})
    _list(world, chat, who="cyd", name="snacks")
    assert world.do("cyd", "GET", f"/{chat}/widgets")["can_manage"] is True


def test_everyone_edits_the_one_shared_list(world, chat):
    made = _list(world, chat)
    before = len(_messages(world, chat))
    assert made["list"] == {"items": []} and made["updated_by"] == "ann"
    a = _edit(world, chat, made["id"], op="add_item", text="  lanterns ")
    b = _edit(world, chat, made["id"], who="cyd", op="add_item", text="tea")
    first, second = b["list"]["items"]
    assert (first["text"], second["text"], a["updated_by"], b["updated_by"]) == ("lanterns", "tea", "ben", "cyd")  # fmt: skip
    ticked = _edit(world, chat, made["id"], who="ann", op="set_item", item_id=first["id"], rev=1, done=True)  # fmt: skip
    assert ticked["list"]["items"][0] == {"id": first["id"], "text": "lanterns", "done": True, "rev": 2}  # fmt: skip
    gone = _edit(world, chat, made["id"], op="remove_item", item_id=second["id"])
    assert [i["text"] for i in gone["list"]["items"]] == ["lanterns"]
    assert len(_messages(world, chat)) == before  # edits never post into the conversation


def test_a_stale_change_to_the_same_item_shows_the_newer_one_first(world, chat):
    made = _list(world, chat)
    item = _edit(world, chat, made["id"], op="add_item", text="tea")["list"]["items"][0]
    other = _edit(world, chat, made["id"], op="add_item", text="cups")["list"]["items"][1]
    _edit(world, chat, made["id"], who="ann", op="set_item", item_id=item["id"], rev=1, text="green tea")  # fmt: skip
    clash = _edit(world, chat, made["id"], who="cyd", expect=409, op="set_item", item_id=item["id"], rev=1, done=True)  # fmt: skip
    assert clash["detail"]["message"] == "Someone changed this first"
    assert clash["detail"]["widget"]["list"]["items"][0]["text"] == "green tea"
    # A different item, changed from the same old copy, goes through.
    _edit(world, chat, made["id"], who="cyd", op="set_item", item_id=other["id"], rev=1, done=True)


def test_a_tally_never_goes_below_zero(world, chat):
    made = world.do(
        "ann", "POST", f"/{chat}/widgets", json={"kind": "tally", "name": "who's coming"}
    )
    counter = _edit(world, chat, made["id"], op="add_counter", label="yes")["tally"]["counters"][0]
    _edit(world, chat, made["id"], op="bump", counter_id=counter["id"], by=1)
    _edit(world, chat, made["id"], op="bump", counter_id=counter["id"], by=-1)
    after = _edit(world, chat, made["id"], op="bump", counter_id=counter["id"], by=-1)
    assert after["tally"]["counters"][0]["count"] == 0
    _edit(world, chat, made["id"], expect=400, op="bump", counter_id=counter["id"], by=5)


def test_a_note_refuses_a_save_over_someone_elses(world, chat):
    made = world.do("ann", "POST", f"/{chat}/widgets", json={"kind": "note", "name": "plan"})
    saved = _edit(
        world, chat, made["id"], op="set_text", text="meet at ten", version=made["version"]
    )
    clash = _edit(world, chat, made["id"], who="cyd", expect=409, op="set_text", text="nine?", version=made["version"])  # fmt: skip
    assert clash["detail"]["widget"]["note"]["text"] == "meet at ten"
    _edit(world, chat, made["id"], who="cyd", op="set_text", text="nine?", version=saved["version"])
    _edit(world, chat, made["id"], expect=400, op="add_item", text="x")  # not something a note does


def test_removing_archives_and_an_admin_restores(world, chat):
    made = _list(world, chat)
    _edit(world, chat, made["id"], op="add_item", text="tea")
    world.do("ben", "DELETE", f"/{chat}/widgets/{made['id']}", 403)
    world.do("ann", "DELETE", f"/{chat}/widgets/{made['id']}")
    assert world.do("ben", "GET", f"/{chat}/widgets")["widgets"] == []
    world.do("ben", "GET", f"/{chat}/widgets", 403, params={"archived": True})
    _edit(world, chat, made["id"], expect=403, op="add_item", text="cups")
    archived = world.do("ann", "GET", f"/{chat}/widgets", params={"archived": True})["widgets"]
    assert [w["id"] for w in archived] == [made["id"]]
    back = world.do("ann", "POST", f"/{chat}/widgets/{made['id']}/restore")
    assert back["archived_at"] is None and back["list"]["items"][0]["text"] == "tea"


def test_widgets_are_capped_and_named(world, chat):
    world.do("ann", "POST", f"/{chat}/widgets", 400, json={"kind": "list", "name": "   "})
    world.do("ann", "POST", f"/{chat}/widgets", 422, json={"kind": "poll", "name": "x"})
    for i in range(MAX_WIDGETS):
        _list(world, chat, name=f"list {i}")
    world.do("ann", "POST", f"/{chat}/widgets", 400, json={"kind": "list", "name": "one more"})


def test_another_chats_widget_is_not_found(world, chat):
    made = _list(world, chat)
    other = world.chat("dee", "ann")
    world.do("dee", "PUT", f"/{other}/tools", json=ON)
    world.do("dee", "POST", f"/{other}/widgets/{made['id']}/edit", 404, json={"op": "add_item", "text": "x"})  # fmt: skip


def test_someone_muted_cannot_edit(world, chat):
    made = _list(world, chat)
    world.do(
        "ann", "POST", f"/{chat}/mutes", json={"username": "cyd", "hours": 1, "rule": "site:spam"}
    )
    _edit(world, chat, made["id"], who="cyd", expect=403, op="add_item", text="x")


# ── One letter over ──────────────────────────────────────────────────


def _game(world, chat, partner="ben", word="cold"):
    asked = world.do("ann", "POST", f"/{chat}/games", json={"partner": partner, "word": word})
    return asked["id"]


def _card(world, chat, who="cyd"):
    return next(m for m in _messages(world, chat, who) if m["kind"] == "game")


def test_a_game_is_asked_quietly_and_one_card_appears_on_accepting(world, chat):
    game = _game(world, chat, word="COLD")
    assert not [m for m in _messages(world, chat) if m["kind"] == "game"]
    waiting = world.do("ben", "GET", f"/{chat}/games")
    assert waiting["asked_me"][0] | {"created_at": 0} == {"id": game, "by": "ann", "word": "cold", "created_at": 0}  # fmt: skip
    assert world.do("ann", "GET", f"/{chat}/games")["mine"][0]["status"] == "asked"
    world.do("ben", "POST", f"/{chat}/games/{game}/accept")
    card = _card(world, chat)
    assert card["username"] == "ann"
    assert card["game"] | {} == {
        "id": game, "players": ["ann", "ben"], "status": "on", "word": "cold", "moves": [],
        "turn": "ben", "my_turn": False, "ended_by": None,
    }  # fmt: skip
    assert world.do("ben", "GET", f"/{chat}/games") == {"asked_me": [], "mine": []}


def test_moves_change_the_card_in_place_and_follow_the_rules(world, chat):
    game = _game(world, chat)
    world.do("ben", "POST", f"/{chat}/games/{game}/accept")
    before = len(_messages(world, chat))
    move = f"/{chat}/games/{game}/move"
    world.do("ann", "POST", move, 409, json={"word": "cord"})  # not her turn
    world.do("cyd", "POST", move, 403, json={"word": "cord"})  # not a player
    world.do("ben", "POST", move, 400, json={"word": "card"})  # two letters changed
    world.do("ben", "POST", move, 400, json={"word": "cold"})  # nothing changed
    world.do("ben", "POST", move, 400, json={"word": "co1d"})
    world.do("ben", "POST", move, 400, json={"word": "colds"})
    got = world.do("ben", "POST", move, json={"word": "Cord"})
    assert (got["word"], got["turn"], got["my_turn"]) == ("cord", "ann", False)
    passed = world.do("ann", "POST", move, json={"pass": True})
    assert passed["word"] == "cord" and passed["moves"][-1]["word"] is None
    assert len(_messages(world, chat)) == before  # no new message for a move
    assert _card(world, chat)["game"]["moves"][0]["by"] == "ben"


def test_either_player_can_end_it(world, chat):
    game = _game(world, chat)
    world.do("ben", "POST", f"/{chat}/games/{game}/accept")
    world.do("cyd", "POST", f"/{chat}/games/{game}/end", 403)
    ended = world.do("ben", "POST", f"/{chat}/games/{game}/end")
    assert (ended["status"], ended["ended_by"], ended["turn"]) == ("ended", "ben", None)
    world.do("ann", "POST", f"/{chat}/games/{game}/move", 403, json={"pass": True})


def test_declining_is_quiet(world, chat):
    game = _game(world, chat)
    world.do("cyd", "POST", f"/{chat}/games/{game}/decline", 404)  # not asked of cyd
    world.do("ben", "POST", f"/{chat}/games/{game}/decline")
    assert world.do("ann", "GET", f"/{chat}/games")["mine"][0]["status"] == "declined"
    world.do("ben", "POST", f"/{chat}/games/{game}/accept", 404)
    assert not [m for m in _messages(world, chat) if m["kind"] == "game"]


def test_a_partner_must_be_here_and_a_block_is_never_revealed(world, chat):
    world.do("ann", "POST", f"/{chat}/games", 400, json={"partner": "dee", "word": "cold"})
    world.do("ann", "POST", f"/{chat}/games", 400, json={"partner": "ann", "word": "cold"})
    world.client.post("/blocks/ann", headers=world.heads["ben"])
    refused = world.do(
        "ann", "POST", f"/{chat}/games", 400, json={"partner": "ben", "word": "cold"}
    )
    assert refused["detail"] == "Pick someone else in this chat"


def test_one_open_ask_per_partner(world, chat):
    _game(world, chat)
    world.do("ann", "POST", f"/{chat}/games", 400, json={"partner": "ben", "word": "warm"})


# ── Catch-up ─────────────────────────────────────────────────────────


def _flood(world, chat, count, sender="cyd", thread_of=None):
    user_id = world.users[sender].id
    world.db.add_all(
        GroupMessage(
            chat_id=chat,
            sender_id=user_id,
            kind="text",
            text=f"m{i}",
            created_at=1,
            thread_of=thread_of,
        )  # fmt: skip
        for i in range(count)
    )
    world.db.commit()


def test_no_digest_under_500_unread(world, chat):
    _flood(world, chat, CATCH_UP_FROM - 1)
    got = world.do("ben", "GET", f"/{chat}/catch-up")
    assert got["digest"] is None and got["unread"] >= CATCH_UP_FROM - 1


def test_a_busy_stretch_gets_a_short_digest(world, chat):
    world.do("ann", "PUT", f"/{chat}/tools", json={"polls_events": True})
    root = world.say("ann", chat, "who's bringing the lanterns?")
    _flood(world, chat, CATCH_UP_FROM)
    _flood(world, chat, 4, thread_of=root)
    world.do("ann", "POST", f"/{chat}/polls", json={"question": "which day?", "options": ["sat", "sun"], "closes_at": int(time.time()) + 3600})  # fmt: skip
    got = world.do("ben", "GET", f"/{chat}/catch-up")
    assert got["unread"] >= CATCH_UP_FROM
    digest = got["digest"]
    assert digest["threads"] == [{"root_id": root, "text": "who's bringing the lanterns?", "replies": 4}]  # fmt: skip
    assert [p["question"] for p in digest["polls"]] == ["which day?"]
    # Whoever sent them all has nothing to catch up on.
    assert world.do("cyd", "GET", f"/{chat}/catch-up")["digest"] is None


def test_the_digest_leaves_out_what_this_member_cannot_read(world, chat):
    _flood(world, chat, CATCH_UP_FROM)
    member = (
        world.db.query(GroupMember).filter_by(chat_id=chat, user_id=world.users["ben"].id).one()
    )
    newest = world.db.query(GroupMessage.id).order_by(GroupMessage.id.desc()).first()[0]
    member.history = [[chat, newest, None]]  # e.g. joined after all of it
    world.db.commit()
    assert world.do("ben", "GET", f"/{chat}/catch-up") == {"unread": 0, "digest": None}
