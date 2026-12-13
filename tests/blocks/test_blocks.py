"""Blocking: both ways, everywhere, and it ends follows and Top Friends."""

import pytest


@pytest.fixture()
def pair(create_user, auth_header, create_post):
    ann, ben = create_user(username="ann"), create_user(username="ben")
    post = create_post(ann, text="ann's post")
    return ann, ben, auth_header("ann"), auth_header("ben"), post


def test_block_hides_posts_both_ways(client, pair):
    ann, ben, h_ann, h_ben, post = pair
    assert client.get(f"/posts/{post.id}", headers=h_ben).status_code == 200
    assert client.post("/blocks/ann", headers=h_ben).json()["status"] == "blocked"
    assert client.get(f"/posts/{post.id}", headers=h_ben).status_code == 404
    assert client.get(f"/posts/{post.id}", headers=h_ann).status_code == 200  # her own


def test_blocked_person_cant_see_the_blocker_either(client, pair, create_post):
    ann, ben, h_ann, h_ben, post = pair
    ben_post = create_post(ben, text="ben's post")
    client.post("/blocks/ann", headers=h_ben)
    assert client.get(f"/posts/{ben_post.id}", headers=h_ann).status_code == 404


def test_block_ends_follows_and_stops_new_ones(client, pair):
    ann, ben, h_ann, h_ben, _ = pair
    client.post("/follow/ben", headers=h_ann)
    client.post("/follow/ann", headers=h_ben)
    client.post("/blocks/ben", headers=h_ann)
    assert client.get("/follow/me/following", headers=h_ann).json()["users"] == []
    assert client.post("/follow/ann", headers=h_ben).status_code == 403
    assert client.post("/follow/ben", headers=h_ann).status_code == 403


def test_block_removes_top_friends(client, pair, db_session):
    ann, ben, h_ann, h_ben, _ = pair
    client.post("/follow/ben", headers=h_ann)
    assert (
        client.put(
            "/profile/me/top-friends", json={"usernames": ["ben"]}, headers=h_ann
        ).status_code
        == 200
    )
    client.post("/blocks/ann", headers=h_ben)
    db_session.refresh(ann)
    assert not ann.top_friend_ids


def test_replies_to_a_blocker_are_refused(client, pair):
    ann, ben, h_ann, h_ben, post = pair
    client.post("/blocks/ben", headers=h_ann)
    resp = client.post(
        "/posts/add",
        data={"text": "hi", "parent_post_id": str(post.id), "is_reply": "true"},
        headers=h_ben,
    )
    assert resp.status_code == 403


def test_unblock_and_list(client, pair):
    ann, ben, h_ann, h_ben, post = pair
    client.post("/blocks/ann", headers=h_ben)
    assert client.post("/blocks/ann", headers=h_ben).json()["status"] == "already_blocked"
    assert [b["username"] for b in client.get("/blocks", headers=h_ben).json()["blocks"]] == ["ann"]
    assert client.delete("/blocks/ann", headers=h_ben).json()["status"] == "unblocked"
    assert client.get(f"/posts/{post.id}", headers=h_ben).status_code == 200


def test_cant_block_yourself_or_nobody(client, pair):
    *_, h_ben, _ = pair
    assert client.post("/blocks/ben", headers=h_ben).status_code == 400
    assert client.post("/blocks/nobody", headers=h_ben).status_code == 404


def test_stories_hidden_both_ways(client, pair):
    ann, ben, h_ann, h_ben, _ = pair
    assert (
        client.post(
            "/stories", data={"text": "hi", "background": "ocean"}, headers=h_ann
        ).status_code
        == 200
    )
    client.post("/blocks/ann", headers=h_ben)
    assert client.get("/stories/user/ann", headers=h_ben).json()["stories"] == []
