"""Dunk mode endpoints."""

import time

import pytest

from app.posts.constants import RATIO_MIN_REPLIES
from app.posts.models import PostModel


@pytest.fixture()
def ann(create_user, auth_header):
    create_user(username="ann")
    return auth_header("ann")


def test_off_until_turned_on(client, ann):
    assert client.get("/posts/dunk-mode", headers=ann).json() == {"enabled": False}
    assert client.put("/posts/dunk-mode", json={"enabled": True}, headers=ann).json() == {
        "enabled": True
    }
    assert client.get("/posts/dunk-mode", headers=ann).json() == {"enabled": True}


@pytest.mark.parametrize(("method", "path"), [("get", "/posts/dunk-mode"), ("get", "/posts/dunks")])
def test_needs_a_login(client, method, path):
    assert getattr(client, method)(path).status_code == 401


def test_a_ratio_plays_once(client, ann, create_user, db_session):
    from app.auth.models import User

    me = db_session.query(User).filter(User.username == "ann").one()
    ben = create_user(username="ben")
    post = PostModel(user_id=me.id, text="hot take", unix_timestamp=int(time.time()) - 60, likes=2)
    db_session.add(post)
    db_session.commit()
    db_session.add_all([PostModel(user_id=ben.id, text="no", unix_timestamp=int(time.time()) - 30,
                                  is_reply=True, parent_post_id=post.id) for _ in range(RATIO_MIN_REPLIES)])  # fmt: skip
    db_session.commit()
    assert client.get("/posts/dunks", headers=ann).json() == {"dunks": []}  # mode off
    client.put("/posts/dunk-mode", json={"enabled": True}, headers=ann)
    (dunk,) = client.get("/posts/dunks", headers=ann).json()["dunks"]
    assert (dunk["kind"], dunk["post_text"], dunk["post_author"]) == ("ratioed", "hot take", "ann")
    assert client.post("/posts/dunks/seen", json={"keys": [dunk["key"]]}, headers=ann).json() == {
        "dunks": []
    }
    assert client.get("/posts/dunks", headers=ann).json() == {"dunks": []}


@pytest.mark.parametrize("keys", [["x:1"], ["r:1; drop"], ["r:1"] * 6])
def test_seen_keys_are_checked(client, ann, keys):
    assert client.post("/posts/dunks/seen", json={"keys": keys}, headers=ann).status_code == 422
