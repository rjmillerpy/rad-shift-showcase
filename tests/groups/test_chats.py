"""A chat's life: start, leave, end, revive and fork."""

import time

import pytest

from app.groups.constants import KEEP_SECONDS
from app.groups.models import GroupChat, GroupMember


def test_only_members_can_open_it_and_nobody_is_added_without_accepting(world):
    chat = world.do("ann", "POST", "", json={"name": "  pier   gang ", "usernames": ["ben"]})
    assert chat["name"] == "pier gang"
    assert [m["username"] for m in chat["members"]] == ["ann"]
    for outsider in ("ben", "cyd"):
        world.do(outsider, "GET", f"/{chat['id']}", 404)
        world.do(outsider, "GET", f"/{chat['id']}/messages", 404)
    world.accept("ben", chat["id"])
    assert len(world.do("ben", "GET", f"/{chat['id']}")["members"]) == 2


@pytest.mark.parametrize("name", ["", "   ", "x" * 81])
def test_bad_names(world, name):
    resp = world.client.post("/groups", json={"name": name}, headers=world.heads["ann"])
    assert resp.status_code in (400, 422)


def test_leaving_is_quiet_and_the_longest_serving_admin_takes_over(world):
    chat = world.chat("ann", "ben", "cyd", "dee")
    world.make_admin("ann", chat, "cyd")
    before = len(world.read("dee", chat))
    world.do("ben", "POST", f"/{chat}/leave")
    assert len(world.read("dee", chat)) == before  # no "ben left"
    world.do("ben", "GET", f"/{chat}", 404)
    world.do("ann", "POST", f"/{chat}/leave")
    roles = {m["username"]: m["role"] for m in world.do("dee", "GET", f"/{chat}")["members"]}
    assert roles == {"cyd": "owner", "dee": "member"}


def test_last_one_out_ends_it_and_can_bring_it_back(world):
    chat = world.chat("ann")
    world.do("ann", "POST", f"/{chat}/leave")
    assert [c["id"] for c in world.do("ann", "GET", "/ended")["chats"]] == [chat]
    assert world.do("ann", "POST", f"/{chat}/revive")["my_role"] == "owner"


def test_only_the_owner_ends_it(world):
    chat = world.chat("ann", "ben")
    world.make_admin("ann", chat, "ben")
    world.do("ben", "POST", f"/{chat}/end", 403)
    world.do("ann", "POST", f"/{chat}/end")
    world.do("ben", "GET", f"/{chat}", 404)


class TestRevive:
    def _ended(self, world):
        chat = world.chat("ann", "ben", "cyd")
        world.say("ben", chat, "old times")
        world.do("ann", "POST", f"/{chat}/end")
        return chat

    def test_only_those_who_say_yes_are_back(self, world):
        chat = self._ended(world)
        world.do("ben", "POST", f"/{chat}/revive")
        assert world.invitation("cyd", chat)["kind"] == "revive"
        world.do("cyd", "GET", f"/{chat}", 404)
        world.accept("ann", chat, share_history=True)
        members = {m["username"]: m["role"] for m in world.do("ben", "GET", f"/{chat}")["members"]}
        assert members == {"ben": "owner", "ann": "member"}

    def test_old_messages_need_everyone_who_returned_to_agree(self, world):
        chat = self._ended(world)
        world.do("ben", "POST", f"/{chat}/revive")
        assert world.texts("ben", chat) == ["old times"]
        world.accept("ann", chat, share_history=False)
        assert world.texts("ben", chat) == world.texts("ann", chat) == []
        assert world.do("ben", "GET", f"/{chat}")["older_messages_waiting"] is True
        world.do("ann", "POST", f"/{chat}/leave")
        assert world.texts("ben", chat) == ["old times"]

    def test_a_refusal_outlives_the_next_revival(self, world):
        chat = self._ended(world)
        world.do("ben", "POST", f"/{chat}/revive")
        world.accept("ann", chat, share_history=False)
        world.do("ben", "POST", f"/{chat}/end")
        world.do("ben", "POST", f"/{chat}/revive")
        assert world.texts("ben", chat) == []

    def test_never_reunites_people_who_blocked_each_other(self, world):
        chat = self._ended(world)
        world.client.post("/blocks/ann", headers=world.heads["cyd"])
        world.do("ann", "POST", f"/{chat}/revive")
        assert world.invitation("cyd", chat) is None
        assert world.invitation("ben", chat) is not None

    def test_a_block_after_the_invite_still_counts(self, world):
        chat = self._ended(world)
        world.do("ann", "POST", f"/{chat}/revive")
        inv = world.invitation("cyd", chat)
        world.client.post("/blocks/cyd", headers=world.heads["ann"])
        world.do("cyd", "POST", f"/invitations/{inv['id']}/accept", 404, json={"rules_version": 1})

    def test_not_after_thirty_days_nor_by_outsiders(self, world):
        chat = self._ended(world)
        world.do("dee", "POST", f"/{chat}/revive", 404)
        world.db.get(GroupChat, chat).ended_at = int(time.time()) - KEEP_SECONDS - 5
        world.db.commit()
        world.do("ann", "POST", f"/{chat}/revive", 404)


class TestFork:
    def test_takes_the_willing_their_history_and_the_rules(self, world):
        chat = world.chat("ann", "ben", "cyd", rules=["Be kind"])
        world.say("cyd", chat, "before")
        new = world.do("ben", "POST", f"/{chat}/fork", json={"name": "pier 2"})
        assert [r["text"] for r in new["rules"]] == ["Be kind"]
        world.say("cyd", chat, "after the fork")
        assert world.invitation("ann", new["id"]) is None  # the owner isn't asked by default
        world.accept("cyd", new["id"])
        world.say("cyd", new["id"], "better here")
        assert world.texts("ben", new["id"]) == ["before", "better here"]
        assert world.texts("cyd", new["id"]) == ["before", "better here"]
        world.do("cyd", "GET", f"/{chat}")  # still in the old one until they leave it

    def test_each_sees_only_the_history_they_were_part_of(self, world):
        chat = world.chat("ann", "ben")
        world.say("ann", chat, "early secret")
        world.do("ann", "POST", f"/{chat}/invitations", json={"usernames": ["cyd"]})
        world.accept("cyd", chat)
        world.say("ann", chat, "hello cyd")
        new = world.do("ben", "POST", f"/{chat}/fork", json={"name": "pier 2"})
        world.accept("cyd", new["id"])
        assert world.texts("cyd", new["id"]) == ["hello cyd"]
        assert world.texts("ben", new["id"]) == ["early secret", "hello cyd"]

    def test_old_messages_are_read_only_there_and_a_deletion_follows(self, world):
        chat = world.chat("ann", "ben")
        old = world.say("ann", chat, "oops")
        new = world.do("ben", "POST", f"/{chat}/fork", json={"name": "pier 2"})["id"]
        world.do(
            "ben", "PUT", f"/{new}/messages/{old}/reaction", 400, json={"emoji": "👍", "on": True}
        )
        world.do("ben", "POST", f"/{new}/messages/{old}/remove", 404, json={"rule": "site:spam"})
        world.do("ann", "DELETE", f"/{chat}/messages/{old}")
        assert world.texts("ben", new) == [None]


def test_limits(world, monkeypatch):
    monkeypatch.setattr("app.groups.chats.NEW_CHATS_PER_DAY", 2)
    world.chat("ann")
    world.chat("ann")
    world.do("ann", "POST", "", 429, json={"name": "third"})
    monkeypatch.setattr("app.groups.access.MAX_CHATS", 1)
    chat = world.chat("cyd")
    world.do("cyd", "POST", f"/{chat}/invitations", json={"usernames": ["ann"]})
    world.accept("ann", chat, 400)


def test_settings_and_receipts_are_opt_in_and_mutual(world):
    chat = world.chat("ann", "ben")

    def receipts(who):
        return [m["read_up_to"] for m in world.do(who, "GET", f"/{chat}")["members"]]

    assert receipts("ann") == [None, None]
    on = {"show_receipts": True, "notify": "mentions"}
    assert world.do("ann", "PUT", f"/{chat}/me", json=on)["notify"] == "mentions"
    assert receipts("ben") == [None, None]  # ben doesn't share his, so he doesn't see ann's
    world.do("ben", "PUT", f"/{chat}/me", json=on)
    world.say("ann", chat, "seen?")
    world.read("ben", chat)
    reads = receipts("ann")
    assert reads[0] == reads[1] and reads[0]


def test_unread_counts_and_previews(world):
    chat = world.chat("ann", "ben")
    world.read("ben", chat)
    world.say("ann", chat, "one")
    world.say("ann", chat, "two")
    (row,) = world.do("ben", "GET", "")["chats"]
    assert (row["unread"], row["last_message"]) == (2, "ann: two")
    world.read("ben", chat)
    assert world.do("ben", "GET", "")["chats"][0]["unread"] == 0
    assert world.do("ann", "GET", "")["chats"][0]["unread"] == 0


def test_rejoining_shows_only_what_comes_after(world):
    chat = world.chat("ann", "ben")
    world.say("ann", chat, "first visit")
    world.do("ben", "POST", f"/{chat}/leave")
    world.say("ann", chat, "while away")
    world.do("ann", "POST", f"/{chat}/invitations", json={"usernames": ["ben"]})
    world.accept("ben", chat)
    assert world.texts("ben", chat) == []
    assert world.db.query(GroupMember).filter_by(chat_id=chat).count() == 2
