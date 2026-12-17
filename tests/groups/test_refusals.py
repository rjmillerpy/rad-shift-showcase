"""Asking twice, asking too late, and asking for too much."""

import pytest

from app.groups import invites
from app.groups.models import GroupAction, GroupBan

SPAM = {"rule": "site:spam"}


@pytest.fixture()
def chat(world):
    return world.chat("ann", "ben")


def test_renaming_is_announced_and_logged(world, chat):
    world.do("ben", "PUT", f"/{chat}/name", 403, json={"name": "mine"})
    assert world.do("ann", "PUT", f"/{chat}/name", json={"name": " dock "})["name"] == "dock"
    assert world.do("ben", "GET", f"/{chat}/log")["actions"][0]["detail"] == "dock"


def test_invites_have_a_daily_limit(world, chat, monkeypatch):
    monkeypatch.setattr(invites, "INVITES_PER_DAY", 2)
    ask = {"usernames": ["cyd", "dee", "eve"]}
    world.do("ann", "POST", f"/{chat}/invitations", 429, json=ask)


def test_an_answered_invitation_is_gone(world, chat):
    world.do("ann", "POST", f"/{chat}/invitations", json={"usernames": ["cyd"]})
    inv = world.invitation("cyd", chat)["id"]
    world.do("cyd", "POST", f"/invitations/{inv}/decline")
    world.do("cyd", "POST", f"/invitations/{inv}/accept", 404, json={"rules_version": 1})


def test_links_have_a_limit_and_bans_beat_them(world, chat, monkeypatch):
    (link,) = world.do("ann", "POST", f"/{chat}/links", json={"max_uses": 5})["links"]
    monkeypatch.setattr(invites, "MAX_LINKS", 1)
    world.do("ann", "POST", f"/{chat}/links", 400, json={})
    world.do("ann", "DELETE", f"/{chat}/links/999", 404)
    path = f"/join/{link['token']}"
    assert world.do("ben", "POST", path, json={"rules_version": 1})["id"] == chat  # already in
    world.do("ann", "POST", f"/{chat}/bans", json={"username": "ben", **SPAM})
    world.do("ben", "GET", path, 404)
    world.do("ben", "POST", path, 404, json={"rules_version": 1})


def test_doing_the_same_thing_twice_changes_and_logs_nothing(world, chat, db_session):
    msg = world.say("ben", chat, "hi")
    world.do("ann", "POST", f"/{chat}/messages/{msg}/restore")
    world.do("ann", "DELETE", f"/{chat}/mutes/ben")
    world.do("ann", "PUT", f"/{chat}/members/ben/role", json={"role": "member"})
    assert db_session.query(GroupAction).count() == 0
    for _ in range(2):
        world.do("ann", "POST", f"/{chat}/messages/{msg}/remove", json=SPAM)
    assert db_session.query(GroupAction).count() == 1


def test_people_who_arent_there(world, chat):
    ban = {"username": "cyd", **SPAM}
    world.do("ann", "POST", f"/{chat}/bans", 404, json=ban)
    world.do("ann", "POST", f"/{chat}/bans", 404, json={**ban, "username": "nobody"})
    world.do("ben", "POST", f"/{chat}/leave")
    world.do("ann", "POST", f"/{chat}/bans", 404, json={**ban, "username": "ben", "days": 0})
    world.do("ann", "PUT", f"/{chat}/members/ben/role", 404, json={"role": "admin"})


def test_a_ban_over_is_over_and_one_at_a_time(world, chat, db_session):
    ban = {"username": "ben", **SPAM}
    world.do("ann", "POST", f"/{chat}/bans", json=ban)
    world.do("ann", "POST", f"/{chat}/bans", 400, json=ban)
    row = db_session.query(GroupBan).one()
    row.expires_at = 1
    db_session.commit()
    world.do("ann", "DELETE", f"/{chat}/bans/{row.id}", 404)


def test_the_log_pages_back(world, chat):
    for name in ("a", "b"):
        world.do("ann", "PUT", f"/{chat}/name", json={"name": name})
    newest, oldest = world.do("ben", "GET", f"/{chat}/log")["actions"]
    older = world.do("ben", "GET", f"/{chat}/log", params={"before": newest["id"]})["actions"]
    assert older == [oldest]
