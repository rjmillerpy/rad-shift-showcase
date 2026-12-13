"""Notifications: grouped, quiet, never from blocked people, each kind can be turned off."""

import pytest


@pytest.fixture()
def setup(create_user, auth_header, create_post):
    users = {n: create_user(username=n) for n in ("ann", "ben", "cyd")}
    heads = {n: auth_header(n) for n in users}
    post = create_post(users["ann"], text="ann's post")
    return users, heads, post


def _groups(client, h):
    return client.get("/notifications", headers=h).json()


def test_likes_on_one_post_group_together(client, setup):
    users, heads, post = setup
    client.post(f"/posts/like/{post.id}", headers=heads["ben"])
    client.post(f"/posts/like/{post.id}", headers=heads["cyd"])
    got = _groups(client, heads["ann"])
    [group] = got["groups"]
    assert (group["kind"], group["actor_count"], sorted(group["actors"])) == (
        "like",
        2,
        ["ben", "cyd"],
    )
    assert got["unread"] == 2


def test_like_unlike_like_makes_one_row(client, setup):
    users, heads, post = setup
    for _ in range(3):
        client.post(f"/posts/like/{post.id}", headers=heads["ben"])
    assert _groups(client, heads["ann"])["unread"] == 1


def test_no_notification_for_your_own_like(client, setup):
    users, heads, post = setup
    client.post(f"/posts/like/{post.id}", headers=heads["ann"])
    assert _groups(client, heads["ann"])["groups"] == []


def test_replies_reposts_and_follows(client, setup):
    users, heads, post = setup
    client.post(
        "/posts/add",
        data={"text": "nice", "parent_post_id": str(post.id), "is_reply": "true"},
        headers=heads["ben"],
    )
    client.post(f"/posts/repost/{post.id}", headers=heads["cyd"])
    client.post("/follow/ann", headers=heads["cyd"])
    kinds = sorted(g["kind"] for g in _groups(client, heads["ann"])["groups"])
    assert kinds == ["follow", "reply", "repost"]


def test_blocked_people_make_no_notifications_and_old_ones_vanish(client, setup):
    users, heads, post = setup
    client.post(f"/posts/like/{post.id}", headers=heads["ben"])
    client.post("/blocks/ben", headers=heads["ann"])
    assert _groups(client, heads["ann"])["groups"] == []
    assert client.get("/notifications/unread", headers=heads["ann"]).json()["unread"] == 0


def test_kinds_can_be_turned_off(client, setup):
    users, heads, post = setup
    assert client.put(
        "/notifications/settings", json={"off": ["like"]}, headers=heads["ann"]
    ).json()["off"] == ["like"]
    client.post(f"/posts/like/{post.id}", headers=heads["ben"])
    client.post("/follow/ann", headers=heads["ben"])
    assert [g["kind"] for g in _groups(client, heads["ann"])["groups"]] == ["follow"]
    assert (
        client.put(
            "/notifications/settings", json={"off": ["nonsense"]}, headers=heads["ann"]
        ).status_code
        == 422
    )


def test_mark_read(client, setup):
    users, heads, post = setup
    client.post(f"/posts/like/{post.id}", headers=heads["ben"])
    client.post("/notifications/read", headers=heads["ann"])
    got = _groups(client, heads["ann"])
    assert got["unread"] == 0 and got["groups"][0]["unread"] is False
