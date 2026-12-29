"""You can always see what was decided about you, and appeal it once."""

import time

import pytest

from app.admin.models import AdminAction


@pytest.fixture()
def decided(create_user, db_session):
    boss = create_user(username="boss", is_admin=True)
    who = create_user(username="who")

    def make(kind="delete_post", at=None, **metadata):
        action = AdminAction(
            admin_user_id=boss.id, action_type=kind, target_type="post", target_id=1,
            reason="ads", rule="spam", affected_user_id=who.id, action_metadata=metadata,
            unix_timestamp=at or int(time.time()),
        )  # fmt: skip
        db_session.add(action)
        db_session.commit()
        return action.id

    make.who = who
    return make


def _mine(client, head):
    return client.get("/moderation/mine", headers=head).json()


def test_what_why_and_one_appeal(client, auth_header, decided):
    made, head = decided(about="buy coins"), auth_header("who")
    body = _mine(client, head)
    (row,) = body["decisions"]
    assert (row["what"], row["about"], row["rule"], row["reason"], row["can_appeal"]) == (
        "Your post was removed", "buy coins", "Spam", "ads", True,
    )  # fmt: skip
    assert "boss" not in str(body)
    path = f"/moderation/decisions/{made}/appeal"
    assert client.post(path, json={"text": "a joke"}, headers=head).status_code == 200
    row = _mine(client, head)["decisions"][0]
    assert row["can_appeal"] is False
    assert row["appeal"] == {"status": "pending", "text": "a joke", "note": None}
    assert client.post(path, json={"text": "again"}, headers=head).status_code == 409


def test_not_someone_elses_nor_an_old_one(client, auth_header, create_user, decided):
    made, old = decided(), decided(at=1_000)
    create_user(username="nosy")
    for who, action, status in (("nosy", made, 404), ("who", 9999, 404), ("who", old, 400)):
        path = f"/moderation/decisions/{action}/appeal"
        resp = client.post(path, json={"text": "x"}, headers=auth_header(who))
        assert resp.status_code == status


@pytest.mark.parametrize("how", [{"is_banned": True}, {"suspended_until": 2**31 - 1}])
def test_banned_and_suspended_people_can_still_appeal_and_nothing_else(
    client, auth_header, db_session, decided, how
):
    made, head = decided("suspend_user"), auth_header("who")
    for key, value in how.items():
        setattr(decided.who, key, value)
    db_session.commit()
    assert client.post("/posts/add", data={"text": "hi"}, headers=head).status_code == 403
    body = _mine(client, head)
    assert (body["banned"], body["suspended_until"]) == (
        how.get("is_banned", False), how.get("suspended_until"),
    )  # fmt: skip
    path = f"/moderation/decisions/{made}/appeal"
    assert client.post(path, json={"text": "sorry"}, headers=head).status_code == 200


def test_signing_in_is_needed(client):
    assert client.get("/moderation/mine").status_code == 401


def test_the_rules_are_public_and_say_opinions_are_safe(client):
    body = client.get("/moderation/rules").json()
    assert len(body["rules"]) == 9 and "pinion" in body["principle"]
    assert "porn" in {r["key"] for r in body["rules"]}  # banned site-wide: the site is 14+
    assert "self_harm" in {r["key"] for r in body["rules"]}  # removed, never just labelled
