"""Messages: text, pictures, live posts, replies, reactions, mentions and deletion."""

from unittest.mock import patch

import pytest

from app.groups.messages import is_emoji, mentions
from tests.conftest import test_engine
from tests.helpers import real_image


def _bell(world, who):
    return world.client.get("/notifications", headers=world.heads[who]).json()["groups"]


def test_a_shared_post_stays_live(world, create_post):
    chat = world.chat("ann", "ben")
    post = create_post(world.users["cyd"], text="look at this")
    world.do("ann", "POST", f"/{chat}/messages", data={"post_id": post.id, "text": "ha"})
    shared = world.read("ben", chat)[-1]
    assert (shared["kind"], shared["text"], shared["post"]["text"]) == (
        "post",
        "ha",
        "look at this",
    )
    assert shared["post"]["likes"] == 0
    world.client.post(f"/posts/like/{post.id}", headers=world.heads["ben"])
    shared = world.read("ben", chat)[-1]
    assert shared["post"]["likes"] == 1 and shared["post"]["liked_by_me"]
    world.client.post("/blocks/cyd", headers=world.heads["ben"])
    assert world.read("ben", chat)[-1]["post"] is None  # blocking covers shared posts too


def test_drafts_cant_be_shared(world, create_post):
    chat = world.chat("ann")
    draft = create_post(world.users["ann"], is_draft=True)
    world.do("ann", "POST", f"/{chat}/messages", 404, data={"post_id": draft.id})


def test_pictures_get_an_address_nobody_can_guess(world):
    chat = world.chat("ann")
    files = {"image": ("me.png", real_image("PNG"), "image/png")}
    world.do("ann", "POST", f"/{chat}/messages", files=files)
    url = world.read("ann", chat)[-1]["image_url"]
    name = url.rsplit("/", 1)[-1]
    assert (
        "/group_images/" in url and "ann" not in name.lower().split(".")[0][:3] and len(name) > 40
    )


def test_refused_messages(world):
    chat = world.chat("ann")
    world.do("ann", "POST", f"/{chat}/messages", 400, data={"text": "   "})
    world.do("ann", "POST", f"/{chat}/messages", 422, data={"text": "x" * 4001})
    bad = {"image": ("x.png", b"not a picture", "image/png")}
    world.do("ann", "POST", f"/{chat}/messages", 400, files=bad)
    with patch("app.groups.messages.MAX_IMAGE_BYTES", 10):
        big = {"image": ("x.png", real_image("PNG"), "image/png")}
        world.do("ann", "POST", f"/{chat}/messages", 400, files=big)


def test_replies_quote_and_ring_the_bell_once(world):
    chat = world.chat("ann", "ben")
    first = world.say("ann", chat, "who's in?")
    world.say("ben", chat, "me", reply_to=first)
    assert world.read("ann", chat)[-1]["reply_to"] == {
        "id": first, "username": "ann", "text": "who's in?",
    }  # fmt: skip
    world.say("ben", chat, "@ann really")
    assert [g["kind"] for g in _bell(world, "ann")] == ["chat_mention"]


def test_you_cant_reply_to_what_you_cant_see(world):
    mine, other = world.chat("ann"), world.chat("ben")
    secret = world.say("ben", other, "secret")
    world.do("ann", "POST", f"/{mine}/messages", 404, data={"text": "?", "reply_to": secret})


def test_mentions_respect_the_mute_setting(world):
    chat = world.chat("ann", "ben")
    world.do("ben", "PUT", f"/{chat}/me", json={"show_receipts": False, "notify": "none"})
    world.say("ann", chat, "@ben hey")
    assert "chat_mention" not in [g["kind"] for g in _bell(world, "ben")]
    assert world.read("ben", chat)[-1]["mentions_me"] is True


@pytest.mark.parametrize(
    ("text", "name", "found"),
    [("hi @ben!", "ben", True), ("@BEN", "ben", True), ("@benny", "ben", False),
     ("a@ben.com", "ben", False), ("ben", "ben", False), ("@ben-o", "ben", False),
     ("@j.r. hi", "j.r.", True)],
)  # fmt: skip
def test_mentions(text, name, found):
    assert mentions(text, name) is found


@pytest.mark.parametrize(
    ("text", "ok"),
    [("👍", True), ("👩‍💻", True), ("🇺🇸", True), ("❤️", True), ("👍🏽", True),
     ("ok", False), ("", False), ("<b>", False), ("👍x", False)],
)  # fmt: skip
def test_is_emoji(text, ok):
    assert is_emoji(text) is ok


def test_reactions(world):
    chat = world.chat("ann", "ben")
    msg = world.say("ann", chat, "pizza?")
    path = f"/{chat}/messages/{msg}/reaction"
    world.do("ben", "PUT", path, json={"emoji": "🍕", "on": True})
    world.do("ben", "PUT", path, json={"emoji": "🍕", "on": True})
    world.do("ann", "PUT", path, json={"emoji": "🍕", "on": True})
    assert world.read("ann", chat)[-1]["reactions"] == [
        {"emoji": "🍕", "count": 2, "mine": True, "usernames": ["ben", "ann"]}
    ]
    world.do("ben", "PUT", path, 400, json={"emoji": "nope", "on": True})
    world.do("ann", "PUT", path, json={"emoji": "🍕", "on": False})
    assert world.read("ann", chat)[-1]["reactions"][0]["count"] == 1


def test_deleting_your_own_leaves_a_placeholder(world):
    chat = world.chat("ann", "ben")
    msg = world.say("ann", chat, "regret")
    world.do("ben", "DELETE", f"/{chat}/messages/{msg}", 403)
    world.say("ben", chat, "what?", reply_to=msg)
    world.do("ann", "DELETE", f"/{chat}/messages/{msg}")
    *_, gone, reply = world.read("ben", chat)
    assert (gone["state"], gone["text"]) == ("deleted", None)
    assert reply["reply_to"]["text"] is None
    assert "regret" not in str(world.do("ben", "GET", ""))


def test_blocked_peoples_messages_are_hidden_both_ways(world):
    chat = world.chat("ann", "ben", "cyd")
    world.say("ben", chat, "from ben")
    world.say("cyd", chat, "from cyd")
    world.client.post("/blocks/ben", headers=world.heads["cyd"])
    assert world.texts("cyd", chat) == [None, "from cyd"]
    assert world.texts("ben", chat) == ["from ben", None]
    assert world.read("cyd", chat)[-2]["username"] is None
    assert world.texts("ann", chat) == ["from ben", "from cyd"]


def test_paging(world, monkeypatch):
    monkeypatch.setattr("app.groups.messages.PAGE", 3)
    chat = world.chat("ann")
    ids = [world.say("ann", chat, str(n)) for n in range(5)]
    newest = world.do("ann", "GET", f"/{chat}/messages")
    assert ([m["id"] for m in newest["messages"]], newest["has_more"]) == (ids[2:], True)
    older = world.do("ann", "GET", f"/{chat}/messages?before={ids[2]}")
    assert ([m["text"] for m in older["messages"]][1:], older["has_more"]) == (["0", "1"], False)


def test_everyone_in_the_chat_gets_a_live_hint_without_the_text(world, monkeypatch):
    chat = world.chat("ann", "ben")
    sent, wrong_path = [], []
    # SQLite delivers straight to sockets; Postgres sends NOTIFY at commit.
    postgres = test_engine.dialect.name == "postgresql"
    direct, notify = (
        (wrong_path.append, sent.extend) if postgres else (sent.append, wrong_path.extend)
    )
    monkeypatch.setattr("app.realtime.bus.hub.deliver_threadsafe", direct)
    monkeypatch.setattr("app.realtime.bus._notify", lambda _conn, items: notify(items))
    world.say("ann", chat, "a secret")
    assert wrong_path == []
    people = sorted(int(world.users[n].id) for n in ("ann", "ben"))
    assert {"u": people, "e": {"type": "group", "chat_id": chat}} in sent
    assert "a secret" not in str(sent)
