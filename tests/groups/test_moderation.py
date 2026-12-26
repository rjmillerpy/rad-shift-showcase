"""Admins can act, but only by the rules, in the open, and within limits."""

import time

import pytest

from app.admin.models import Report
from app.groups.constants import BAN_BRAKE, DAY
from app.groups.models import GroupBan, GroupMember

SPAM = {"rule": "site:spam"}


@pytest.fixture()
def chat(world):
    made = world.chat("ann", "ben", "cyd", "dee", rules=["No spoilers"])
    world.make_admin("ann", made, "ben")
    return made


def _log(world, chat, who="dee"):
    return world.do(who, "GET", f"/{chat}/log")["actions"]


def _rule(world, chat, number=0):
    return "chat:" + world.do("ann", "GET", f"/{chat}")["rules"][number]["id"]


def _ban(world, chat, who, whom, expect=200, **body):
    body = {"username": whom, **SPAM, **body}
    return world.do(who, "POST", f"/{chat}/bans", expect, json=body)


def test_a_removed_message_leaves_a_placeholder_and_a_public_log_entry(world, chat):
    msg = world.say("cyd", chat, "the butler did it")
    world.do("ben", "POST", f"/{chat}/messages/{msg}/remove", json={"rule": _rule(world, chat)})
    shown = world.read("dee", chat)[-1]
    assert (shown["state"], shown["text"], shown["removed_rule"], shown["username"]) == (
        "removed", None, "Rule 1: No spoilers", "cyd",
    )  # fmt: skip
    entry = _log(world, chat)[0]
    assert (entry["action"], entry["actor"], entry["target"], entry["rule"]) == (
        "remove_message", "ben", "cyd", "Rule 1: No spoilers",
    )  # fmt: skip
    groups = world.client.get("/notifications", headers=world.heads["cyd"]).json()["groups"]
    assert groups[0]["kind"] == "chat_action"
    world.do("ben", "POST", f"/{chat}/messages/{msg}/restore")
    assert world.texts("dee", chat) == ["the butler did it"]


@pytest.mark.parametrize("rule", ["site:opinions", "chat:deadbeef"])
def test_a_made_up_reason_is_refused(world, chat, rule):
    msg = world.say("cyd", chat, "I disagree")
    world.do("ben", "POST", f"/{chat}/messages/{msg}/remove", 400, json={"rule": rule})
    assert world.texts("dee", chat) == ["I disagree"]


def test_every_action_needs_a_rule(world, chat):
    msg = world.say("cyd", chat, "hi")
    world.do("ben", "POST", f"/{chat}/messages/{msg}/remove", 422, json={})
    world.do("ben", "POST", f"/{chat}/bans", 422, json={"username": "cyd", "days": 1})
    world.do("ben", "POST", f"/{chat}/mutes", 422, json={"username": "cyd", "hours": 1})


def test_a_rule_written_afterwards_cant_be_used(world, chat):
    msg = world.say("cyd", chat, "cats are great")
    world.do("ben", "PUT", f"/{chat}/rules", json={"rules": ["No spoilers", "No cats"]})
    assert "changed the rules" in world.read("cyd", chat)[-1]["text"]
    new = _rule(world, chat, 1)
    world.do("ben", "POST", f"/{chat}/messages/{msg}/remove", 400, json={"rule": new})
    _ban(world, chat, "ben", "cyd", 400, rule=new)
    later = world.say("cyd", chat, "cats again")
    world.do("ben", "POST", f"/{chat}/messages/{later}/remove", json={"rule": new})
    # The rule that was always there still applies to the older message.
    world.do("ben", "POST", f"/{chat}/messages/{msg}/remove", json={"rule": _rule(world, chat)})


def test_members_cant_moderate_and_admins_cant_touch_each_other(world, chat):
    msg = world.say("ben", chat, "hi")
    world.make_admin("ann", chat, "dee")
    for who in ("cyd", "dee"):
        world.do(who, "POST", f"/{chat}/messages/{msg}/remove", 403, json=SPAM)
        _ban(world, chat, who, "ben", 403)
    _ban(world, chat, "ben", "ann", 403)
    world.do("ben", "PUT", f"/{chat}/members/cyd/role", 403, json={"role": "admin"})
    world.do("cyd", "PUT", f"/{chat}/rules", 403, json={"rules": []})


def test_mute_says_why_and_until_when(world, chat):
    world.do("ben", "POST", f"/{chat}/mutes", json={"username": "cyd", "hours": 1, **SPAM})
    refused = world.say("cyd", chat, "hello?", 403) is None
    detail = world.client.post(
        f"/groups/{chat}/messages", data={"text": "x"}, headers=world.heads["cyd"]
    ).json()["detail"]
    assert refused and "Site rule: Spam" in detail and "until" in detail
    world.do("ben", "DELETE", f"/{chat}/mutes/cyd")
    world.say("cyd", chat, "hello")


def test_leaving_and_coming_back_doesnt_shake_off_a_mute(world, chat):
    world.do("ben", "POST", f"/{chat}/mutes", json={"username": "cyd", "hours": 24, **SPAM})
    world.do("cyd", "POST", f"/{chat}/leave")
    world.do("ann", "POST", f"/{chat}/invitations", json={"usernames": ["cyd"]})
    world.accept("cyd", chat)
    world.say("cyd", chat, "sneaky", 403)


class TestBans:
    def test_a_ban_expires_by_itself_and_the_person_is_told_the_rule(self, world, chat, db_session):
        _ban(world, chat, "ben", "cyd", days=1)
        detail = world.do("cyd", "GET", f"/{chat}", 403)["detail"]
        assert "Site rule: Spam" in detail
        assert world.do("ann", "POST", f"/{chat}/invitations", json={"usernames": ["cyd"]}) == {
            "invited": []
        }
        ban = db_session.query(GroupBan).one()
        assert ban.expires_at == pytest.approx(time.time() + DAY, abs=5)
        ban.expires_at = 1
        db_session.commit()
        world.do("ann", "POST", f"/{chat}/invitations", json={"usernames": ["cyd"]})
        world.accept("cyd", chat)

    def test_permanent_takes_two_admins(self, world, chat, db_session):
        world.make_admin("ann", chat, "dee")
        _ban(world, chat, "ben", "cyd", permanent=True)
        (ban,) = world.do("ann", "GET", f"/{chat}/bans")["bans"]
        assert ban["awaiting_second_admin"] and ban["expires_at"] is not None
        world.do("ben", "POST", f"/{chat}/bans/{ban['id']}/confirm", 403)
        world.do("dee", "POST", f"/{chat}/bans/{ban['id']}/confirm")
        assert world.do("ann", "GET", f"/{chat}/bans")["bans"][0]["expires_at"] is None

    def test_an_ordinary_ban_cant_be_made_permanent(self, world, chat):
        _ban(world, chat, "ben", "cyd", days=7)
        ban = world.do("ann", "GET", f"/{chat}/bans")["bans"][0]["id"]
        world.do("ann", "POST", f"/{chat}/bans/{ban}/confirm", 400)

    def test_removal_lets_them_come_back(self, world, chat):
        _ban(world, chat, "ben", "cyd", days=0)
        world.do("cyd", "GET", f"/{chat}", 404)
        world.do("ann", "POST", f"/{chat}/invitations", json={"usernames": ["cyd"]})
        world.accept("cyd", chat)

    def test_lifting(self, world, chat):
        _ban(world, chat, "ben", "cyd")
        ban = world.do("dee", "GET", f"/{chat}/bans")["bans"][0]["id"]
        world.do("dee", "DELETE", f"/{chat}/bans/{ban}", 403)
        world.do("ben", "DELETE", f"/{chat}/bans/{ban}")
        assert world.do("dee", "GET", f"/{chat}/bans")["bans"] == []

    def test_a_pending_invite_is_no_way_around_a_ban(self, world, chat):
        _ban(world, chat, "ben", "cyd", days=0)
        world.do("ann", "POST", f"/{chat}/invitations", json={"usernames": ["cyd"]})
        inv = world.invitation("cyd", chat)
        _ban(world, chat, "ben", "cyd", days=7)
        world.do("cyd", "POST", f"/invitations/{inv['id']}/accept", 404, json={"rules_version": 1})


def test_a_mass_ban_is_stopped_and_sent_to_a_site_moderator(world, chat, db_session):
    crowd = world.crowd(chat, BAN_BRAKE + 1)
    for name in crowd[:BAN_BRAKE]:
        _ban(world, chat, "ben", name, days=0)
    _ban(world, chat, "ben", crowd[-1], 429)
    _ban(world, chat, "ben", crowd[-1], 429)
    (report,) = db_session.query(Report).all()
    assert (report.target_type, report.reporter_user_id) == ("chat_bans", None)
    assert report.reported_user_id == world.users["ben"].id and crowd[0] in report.evidence
    assert _log(world, chat)[0]["action"] == "pause_bans"
    world.do("ben", "POST", f"/{chat}/mutes", json={"username": crowd[-1], "hours": 1, **SPAM})
    _ban(world, chat, "ann", crowd[-1])  # other admins aren't affected


def test_handing_over_the_chat(world, chat):
    world.do("ann", "PUT", f"/{chat}/members/cyd/role", json={"role": "owner"})
    roles = {m["username"]: m["role"] for m in world.do("dee", "GET", f"/{chat}")["members"]}
    assert (roles["cyd"], roles["ann"]) == ("owner", "admin")
    assert world.read("dee", chat)[-1]["text"] == "cyd is now the owner"


class TestVotes:
    @pytest.fixture()
    def big(self, world, chat):
        return world.crowd(chat, 20)

    def _vote(self, world, chat, voters, yes=True):
        vote = world.do(voters[0], "GET", f"/{chat}/votes")["votes"][0]["id"]
        for name in voters:
            world.do(name, "POST", f"/{chat}/votes/{vote}", json={"yes": yes})

    def test_only_in_chats_over_twenty(self, world, chat):
        ask = {"kind": "remove_admin", "username": "ben"}
        assert "more than 20" in world.do("cyd", "POST", f"/{chat}/votes", 400, json=ask)["detail"]

    def test_members_can_undo_a_ban(self, world, chat, big, db_session):
        _ban(world, chat, "ben", "cyd", days=30)
        world.do("dee", "POST", f"/{chat}/votes", json={"kind": "overturn_ban", "username": "cyd"})
        self._vote(world, chat, big[:12])
        assert world.do("dee", "GET", f"/{chat}/bans")["bans"] == []
        vote = world.do("dee", "GET", f"/{chat}/votes")["votes"][0]
        assert (vote["status"], vote["yes"], vote["no"]) == ("passed", 12, 0)
        world.accept("cyd", chat)  # they were invited straight back
        _ban(world, chat, "ben", "cyd", 409)  # and can't just be banned again
        entry = next(a for a in _log(world, chat) if a["action"] == "vote_overturn_ban")
        assert (entry["actor"], entry["target"]) == (None, "cyd")

    def test_members_can_remove_an_admin_who_then_cant_be_put_back(self, world, chat, big):
        world.do("cyd", "POST", f"/{chat}/votes", json={"kind": "remove_admin", "username": "ben"})
        self._vote(world, chat, big[:13])
        assert world.do("ben", "GET", f"/{chat}")["my_role"] == "member"
        world.do("ann", "PUT", f"/{chat}/members/ben/role", 409, json={"role": "admin"})

    def test_never_the_owner(self, world, chat, big):
        ask = {"kind": "remove_admin", "username": "ann"}
        world.do("cyd", "POST", f"/{chat}/votes", 400, json=ask)

    def test_totals_stay_secret_until_its_over_and_late_joiners_cant_vote(
        self, world, chat, big, db_session
    ):
        world.do("cyd", "POST", f"/{chat}/votes", json={"kind": "remove_admin", "username": "ben"})
        self._vote(world, chat, big[:3])
        open_vote = world.do("cyd", "GET", f"/{chat}/votes")["votes"][0]
        assert (open_vote["yes"], open_vote["no"], open_vote["my_vote"]) == (None, None, None)
        late = db_session.query(GroupMember).filter_by(user_id=world.users["m19"].id).one()
        late.joined_at = int(time.time()) + 60
        db_session.commit()
        world.do("m19", "POST", f"/{chat}/votes/{open_vote['id']}", 403, json={"yes": True})

    @pytest.mark.parametrize(
        ("yes", "no", "status"), [(4, 0, "failed"), (4, 3, "passed"), (3, 4, "failed")]
    )
    def test_when_time_runs_out(self, world, chat, big, db_session, yes, no, status):
        from app.groups.models import GroupVote

        world.do("cyd", "POST", f"/{chat}/votes", json={"kind": "remove_admin", "username": "ben"})
        self._vote(world, chat, big[:yes])
        if no:
            self._vote(world, chat, big[yes : yes + no], yes=False)
        db_session.query(GroupVote).one().closes_at = 1
        db_session.commit()
        assert world.do("cyd", "GET", f"/{chat}/votes")["votes"][0]["status"] == status
        again = {"kind": "remove_admin", "username": "ben"}
        world.do("cyd", "POST", f"/{chat}/votes", 400 if status == "passed" else 409, json=again)


def test_a_chat_admin_can_remove_pornography_under_the_site_rule(world):
    chat = world.chat("ann", "ben")
    sent = world.say("ben", chat, "a link to something explicit")
    world.do("ann", "POST", f"/{chat}/messages/{sent}/remove", json={"rule": "site:porn"})
    shown = next(
        m for m in world.do("ann", "GET", f"/{chat}/messages")["messages"] if m["id"] == sent
    )
    assert (shown["state"], shown["removed_rule"]) == ("removed", "Site rule: Pornography")
