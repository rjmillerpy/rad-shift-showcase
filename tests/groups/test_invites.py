"""Getting in: by name, by link, and who can't."""

from datetime import date

import pytest

from app.groups.models import GroupLink


def _link(world, who, chat, **body):
    return world.do(who, "POST", f"/{chat}/links", json=body)["links"][0]


def test_joining_means_accepting_the_rules_you_were_shown(world):
    chat = world.do("ann", "POST", "", json={"name": "pier", "usernames": ["ben"]})["id"]
    stale = world.invitation("ben", chat)["rules_version"]
    world.do("ann", "PUT", f"/{chat}/rules", json={"rules": ["No spoilers"]})
    world.accept("ben", chat, 409, rules_version=stale)
    assert world.invitation("ben", chat)["rules"][0]["text"] == "No spoilers"
    world.accept("ben", chat)


def test_declining_is_final_for_a_while_and_nobody_is_told(world):
    chat = world.do("ann", "POST", "", json={"name": "pier", "usernames": ["ben"]})["id"]
    world.do("ben", "POST", f"/invitations/{world.invitation('ben', chat)['id']}/decline")
    again = world.do("ann", "POST", f"/{chat}/invitations", json={"usernames": ["ben"]})
    assert again["invited"] == ["ben"]  # looks the same to ann
    assert world.invitation("ben", chat) is None


def test_the_bell_rings_once_and_names_the_chat(world):
    world.do("ann", "POST", "", json={"name": "pier", "usernames": ["ben"]})
    (group,) = world.client.get("/notifications", headers=world.heads["ben"]).json()["groups"]
    assert (group["kind"], group["actors"], group["group_chat_name"]) == (
        "chat_invite", ["ann"], "pier",
    )  # fmt: skip


def test_blocked_people_and_unknown_names_are_left_out(world):
    world.client.post("/blocks/ann", headers=world.heads["ben"])
    chat = world.chat("ann")
    got = world.do(
        "ann", "POST", f"/{chat}/invitations", json={"usernames": ["ben", "cyd", "nobody", "ann"]}
    )
    assert got["invited"] == ["cyd"]


def test_under_18s_hear_only_from_people_they_follow(world):
    world.users["ben"].birthdate = date(date.today().year - 15, 1, 1)
    world.users["ann"].birthdate = date(
        date.today().year - 16, 1, 1
    )  # under-18s chat only with each other
    world.db.commit()
    chat = world.chat("ann")
    ask = {"json": {"usernames": ["ben"]}}
    assert world.do("ann", "POST", f"/{chat}/invitations", **ask)["invited"] == []
    token = _link(world, "ann", chat)["token"]
    world.do("ben", "POST", f"/join/{token}", 403, json={"rules_version": 1})
    world.client.post("/follow/ann", headers=world.heads["ben"])
    assert world.do("ann", "POST", f"/{chat}/invitations", **ask)["invited"] == ["ben"]
    world.do("ben", "POST", f"/join/{token}", json={"rules_version": 1})


class TestLinks:
    def test_preview_then_join(self, world):
        chat = world.chat("ann", "cyd", rules=["Be kind"])
        link = _link(world, "ann", chat, max_uses=1)
        world.client.post("/blocks/cyd", headers=world.heads["ben"])
        seen = world.do("ben", "GET", f"/join/{link['token']}")
        assert (seen["name"], seen["member_count"], seen["has_someone_i_blocked"]) == (
            "pier",
            2,
            True,
        )
        world.do("ben", "POST", f"/join/{link['token']}", json={"rules_version": 1})
        world.do("dee", "GET", f"/join/{link['token']}", 404)  # used up

    def test_being_blocked_is_never_revealed(self, world):
        chat = world.chat("ann")
        token = _link(world, "ann", chat)["token"]
        world.client.post("/blocks/ben", headers=world.heads["ann"])
        assert world.do("ben", "GET", f"/join/{token}")["has_someone_i_blocked"] is False

    @pytest.mark.parametrize("how", ["revoked", "expired", "chat ended"])
    def test_dead_links(self, world, how):
        chat = world.chat("ann")
        link = _link(world, "ann", chat)
        if how == "revoked":
            world.do("ann", "DELETE", f"/{chat}/links/{link['id']}")
        elif how == "expired":
            world.db.get(GroupLink, link["id"]).expires_at = 1
            world.db.commit()
        else:
            world.do("ann", "POST", f"/{chat}/end")
        world.do("ben", "GET", f"/join/{link['token']}", 404)
        world.do("ben", "POST", f"/join/{link['token']}", 404, json={"rules_version": 1})

    def test_only_admins_handle_links(self, world):
        chat = world.chat("ann", "ben")
        for method, path in (("GET", ""), ("POST", ""), ("DELETE", "/1")):
            body = {"json": {}} if method == "POST" else {}
            world.do("ben", method, f"/{chat}/links{path}", 403, **body)

    def test_a_full_chat(self, world, monkeypatch):
        monkeypatch.setattr("app.groups.access.MAX_MEMBERS", 1)
        chat = world.chat("ann")
        token = _link(world, "ann", chat)["token"]
        world.do("ben", "POST", f"/join/{token}", 400, json={"rules_version": 1})
