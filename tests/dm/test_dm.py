"""Encrypted DMs: the server stores only ciphertext, delivers to every device, and checks reports."""

from datetime import date

import pytest
from cryptography.exceptions import InvalidTag

from app.admin.models import Report
from app.dm.models import DmMessage
from tests.dm.e2e_client import Device, b64, decrypt, encrypt


@pytest.fixture()
def people(create_user, auth_header, db_session):
    users = {name: create_user(username=name) for name in ("ann", "ben", "cyd")}
    heads = {name: auth_header(name) for name in users}
    return users, heads


def _follow(client, heads, who, whom):
    assert client.post(f"/follow/{whom}", headers=heads[who]).status_code == 200


def _open(client, heads, who, whom):
    resp = client.post("/dm/conversations", json={"username": whom}, headers=heads[who])
    return resp


def _send(client, heads, users, who, conv, device, text):
    body, key = encrypt(text, conv["id"], users[who].id, device.id, conv["devices"])
    return client.post(
        f"/dm/conversations/{conv['id']}/messages", json=body, headers=heads[who]
    ), key


def _setup(client, people, follow=True):
    users, heads = people
    if follow:
        _follow(client, heads, "ben", "ann")
    ann_dev = Device().register(client, heads["ann"])
    ben_dev = Device().register(client, heads["ben"])
    conv = _open(client, heads, "ann", "ben").json()
    return users, heads, ann_dev, ben_dev, conv


class TestDevices:
    def test_register_is_idempotent_and_capped(self, client, people):
        _, heads = people
        dev = Device()
        first = dev.register(client, heads["ann"]).id
        assert dev.register(client, heads["ann"]).id == first
        for _ in range(4):
            Device().register(client, heads["ann"])
        resp = client.put(
            "/dm/devices",
            json={"device_key": Device().name, "public_key": b64(b"\x04" + b"\x01" * 64)},
            headers=heads["ann"],
        )
        assert resp.status_code == 422  # not a point on the curve
        extra = Device()
        resp = client.put(
            "/dm/devices",
            json={
                "device_key": extra.name,
                "public_key": b64(extra.private.public_key().public_bytes(*_x962())),
            },
            headers=heads["ann"],
        )
        assert resp.status_code == 409

    def test_new_key_under_same_name_replaces_the_old_device(self, client, people):
        _, heads = people
        dev = Device().register(client, heads["ann"])
        old = dev.id
        dev.private = Device().private
        dev.register(client, heads["ann"])
        ids = [d["id"] for d in client.get("/dm/devices", headers=heads["ann"]).json()["devices"]]
        assert ids == [dev.id] and dev.id != old

    def test_backup_round_trip_and_weak_settings_refused(self, client, people):
        _, heads = people
        body = {
            "blob": b64(b"x" * 200),
            "salt": b64(b"s" * 16),
            "iv": b64(b"i" * 12),
            "iterations": 600_000,
        }
        assert client.put("/dm/backup", json=body, headers=heads["ann"]).status_code == 200
        got = client.get("/dm/backup", headers=heads["ann"]).json()["backup"]
        assert got["blob"] == body["blob"] and got["iterations"] == 600_000
        weak = {**body, "iterations": 1000}
        assert client.put("/dm/backup", json=weak, headers=heads["ann"]).status_code == 422


def _x962():
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    return Encoding.X962, PublicFormat.UncompressedPoint


class TestMessages:
    def test_round_trip_and_the_server_holds_only_ciphertext(self, client, people, db_session):
        users, heads, ann_dev, ben_dev, conv = _setup(client, people)
        assert conv["status"] == "active"
        resp, _ = _send(client, heads, users, "ann", conv, ann_dev, "meet at the docks at 9")
        assert resp.status_code == 200
        stored = db_session.query(DmMessage).one()
        assert b"docks" not in stored.ciphertext and "docks" not in str(stored.keys)
        got = client.get(
            f"/dm/conversations/{conv['id']}/messages",
            params={"device_id": ben_dev.id},
            headers=heads["ben"],
        )
        [message] = got.json()["messages"]
        assert decrypt(message, conv["id"], ben_dev) == "meet at the docks at 9"
        mine = client.get(
            f"/dm/conversations/{conv['id']}/messages",
            params={"device_id": ann_dev.id},
            headers=heads["ann"],
        )
        assert decrypt(mine.json()["messages"][0], conv["id"], ann_dev) == "meet at the docks at 9"

    def test_every_device_gets_the_message(self, client, people):
        users, heads, ann_dev, ben_dev, _ = _setup(client, people)
        ben_phone = Device().register(client, heads["ben"])
        conv = _open(client, heads, "ann", "ben").json()
        assert len(conv["devices"]) == 3
        _send(client, heads, users, "ann", conv, ann_dev, "hi both")
        got = client.get(
            f"/dm/conversations/{conv['id']}/messages",
            params={"device_id": ben_phone.id},
            headers=heads["ben"],
        )
        assert decrypt(got.json()["messages"][0], conv["id"], ben_phone) == "hi both"

    def test_a_missed_device_is_refused_with_409(self, client, people):
        users, heads, ann_dev, _, conv = _setup(client, people)
        Device().register(
            client, heads["ben"]
        )  # ben added a device after ann loaded the conversation
        resp, _ = _send(client, heads, users, "ann", conv, ann_dev, "hello")
        assert resp.status_code == 409

    def test_nobody_else_can_read_or_post(self, client, people):
        users, heads, ann_dev, _, conv = _setup(client, people)
        cyd_dev = Device().register(client, heads["cyd"])
        assert (
            client.get(
                f"/dm/conversations/{conv['id']}/messages",
                params={"device_id": cyd_dev.id},
                headers=heads["cyd"],
            ).status_code
            == 404
        )
        body, _ = encrypt("x", conv["id"], users["cyd"].id, cyd_dev.id, conv["devices"])
        assert (
            client.post(
                f"/dm/conversations/{conv['id']}/messages", json=body, headers=heads["cyd"]
            ).status_code
            == 404
        )

    def test_tampered_ciphertext_fails_to_decrypt(self, client, people):
        users, heads, ann_dev, ben_dev, conv = _setup(client, people)
        _send(client, heads, users, "ann", conv, ann_dev, "original")
        message = client.get(
            f"/dm/conversations/{conv['id']}/messages",
            params={"device_id": ben_dev.id},
            headers=heads["ben"],
        ).json()["messages"][0]
        # Moved to another conversation (different additional data): refuses to open.
        with pytest.raises(InvalidTag):
            decrypt(message, conv["id"] + 1, ben_dev)


class TestRequests:
    def test_strangers_land_in_requests_and_are_limited(self, client, people, db_session):
        users, heads, ann_dev, ben_dev, conv = _setup(client, people, follow=False)
        assert conv["status"] == "request" and conv["requested_by_me"]
        assert client.get("/dm/conversations", headers=heads["ben"]).json()["conversations"] == []
        for n in range(3):
            assert (
                _send(client, heads, users, "ann", conv, ann_dev, f"hey {n}")[0].status_code == 200
            )
        assert _send(client, heads, users, "ann", conv, ann_dev, "hey??")[0].status_code == 429
        [listed] = client.get("/dm/conversations", headers=heads["ben"]).json()["conversations"]
        assert listed["status"] == "request" and listed["unread"] == 3
        notes = client.get("/notifications", headers=heads["ben"]).json()["groups"]
        assert [g["kind"] for g in notes] == ["message_request"]

    def test_replying_accepts(self, client, people):
        users, heads, ann_dev, ben_dev, conv = _setup(client, people, follow=False)
        _send(client, heads, users, "ann", conv, ann_dev, "hi")
        ben_view = client.get(f"/dm/conversations/{conv['id']}", headers=heads["ben"]).json()
        assert _send(client, heads, users, "ben", ben_view, ben_dev, "hello!")[0].status_code == 200
        assert (
            client.get(f"/dm/conversations/{conv['id']}", headers=heads["ann"]).json()["status"]
            == "active"
        )

    def test_under_18s_only_hear_from_people_they_follow(self, client, people, db_session):
        users, heads = people
        users["ben"].birthdate = date(date.today().year - 15, 1, 1)
        db_session.commit()
        assert _open(client, heads, "ann", "ben").status_code == 403
        _follow(client, heads, "ben", "ann")
        assert _open(client, heads, "ann", "ben").status_code == 200

    def test_blocks_stop_messages_both_ways(self, client, people):
        users, heads, ann_dev, _, conv = _setup(client, people)
        client.post("/blocks/ann", headers=heads["ben"])
        assert _send(client, heads, users, "ann", conv, ann_dev, "hi")[0].status_code == 403
        assert _open(client, heads, "ben", "ann").status_code == 403
        assert client.get("/dm/conversations", headers=heads["ann"]).json()["conversations"] == []


class TestReports:
    def test_report_reveals_exactly_one_verified_message(self, client, people, db_session):
        users, heads, ann_dev, ben_dev, conv = _setup(client, people)
        _send(client, heads, users, "ann", conv, ann_dev, "harmless")
        resp, key = _send(client, heads, users, "ann", conv, ann_dev, "a threat")
        msg_id = resp.json()["id"]
        report = client.post(
            f"/dm/messages/{msg_id}/report",
            json={"key": b64(key), "reason": "threat"},
            headers=heads["ben"],
        )
        assert report.status_code == 200
        row = db_session.query(Report).one()
        assert (row.target_type, row.evidence, row.reported_user_id) == (
            "message",
            "a threat",
            users["ann"].id,
        )

    def test_a_wrong_key_is_refused(self, client, people, db_session):
        users, heads, ann_dev, _, conv = _setup(client, people)
        resp, _ = _send(client, heads, users, "ann", conv, ann_dev, "hello")
        _, other_key = _send(client, heads, users, "ann", conv, ann_dev, "something else")
        forged = client.post(
            f"/dm/messages/{resp.json()['id']}/report",
            json={"key": b64(other_key), "reason": "x"},
            headers=heads["ben"],
        )
        assert forged.status_code == 400
        assert db_session.query(Report).count() == 0

    def test_you_cant_report_your_own_or_others_messages(self, client, people):
        users, heads, ann_dev, _, conv = _setup(client, people)
        resp, key = _send(client, heads, users, "ann", conv, ann_dev, "hello")
        url = f"/dm/messages/{resp.json()['id']}/report"
        assert (
            client.post(
                url, json={"key": b64(key), "reason": "x"}, headers=heads["ann"]
            ).status_code
            == 404
        )
        assert (
            client.post(
                url, json={"key": b64(key), "reason": "x"}, headers=heads["cyd"]
            ).status_code
            == 404
        )
