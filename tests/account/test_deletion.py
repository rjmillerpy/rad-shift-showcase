"""Deleting an account (app/account): asked for, cancelled by signing in, erased after 30 days."""

import io
import json
import time
import zipfile

import pytest
from sqlalchemy import String, cast, select, text

from app.account.data_map import PLACES, Action
from app.account.deletion import GRACE_SECONDS, erase_due_accounts
from app.auth.models import User
from app.auth.sessions import live_sessions
from app.blog.models import BlogPost, BlogView
from app.common.db import Base
from app.posts.models import PostModel
from app.stories.models import Story

NAME, EMAIL, PASSWORD = "zelda_quits", "zelda.quits@example.com", "password123"


@pytest.fixture()
def world(client, create_user, auth_header, create_post, db_session):
    """Zelda, with a bit of everything, and Ann, whose things must survive Zelda leaving."""
    zelda = create_user(username=NAME, email=EMAIL, password=PASSWORD)
    ann = create_user(username="ann")
    z, a = auth_header(NAME), auth_header("ann")
    now = int(time.time())

    hers = create_post(zelda, text="mine, all mine")
    draft = create_post(zelda, text="unsent thoughts", is_draft=True)
    anns = create_post(ann, text="ann's post")
    reply = create_post(ann, text="ann answers", is_reply=True, parent_post_id=hers.id)
    for kind in ("like", "laugh", "save", "share", "repost"):
        assert client.post(f"/posts/{kind}/{anns.id}", headers=z).status_code == 200
    assert client.post(f"/posts/like/{hers.id}", headers=a).status_code == 200
    assert client.post("/follow/ann", headers=z).status_code == 200
    assert client.post(f"/follow/{NAME}", headers=a).status_code == 200
    blog = BlogPost(
        user_id=zelda.id,
        slug="zelda-blog",
        title="Why I left",
        content_html="<p>bye</p>",
        created_at=now,
    )
    db_session.add(blog)
    db_session.flush()
    db_session.add(BlogView(blog_post_id=blog.id, user_id=ann.id, view_timestamp=now))
    db_session.add(Story(user_id=zelda.id, created_at=now, expires_at=now + 86400))
    zelda.bio = f"I am {NAME}, write to {EMAIL}"
    zelda.profile_picture_url = "https://example.com/zelda.png"
    db_session.commit()
    return {"zelda": zelda, "ann": ann, "z": z, "a": a, "posts": (hers, draft, anns, reply)}


def _delete(client, headers, password=PASSWORD):
    return client.post("/auth/delete-account", json={"password": password}, headers=headers)


def _due(db_session, user):
    user.deletion_requested_at = int(time.time()) - GRACE_SECONDS - 1
    db_session.commit()
    return erase_due_accounts(db_session)


def test_the_wrong_password_deletes_nothing(client, world, db_session):
    res = _delete(client, world["z"], password="not it")
    assert res.status_code == 400
    db_session.refresh(world["zelda"])
    assert world["zelda"].deletion_requested_at is None


def test_asking_signs_out_everywhere_and_hides_the_account(client, world, db_session):
    res = _delete(client, world["z"])
    assert res.status_code == 200
    assert res.json()["erase_at"] >= int(time.time()) + GRACE_SECONDS - 5
    assert not live_sessions(world["zelda"], db_session)

    assert client.get(f"/profile/{NAME}").status_code == 404
    shown = [p["text"] for p in client.get("/posts/algo", headers=world["a"]).json()["posts"]]
    assert "mine, all mine" not in shown and "ann's post" in shown


def test_signing_in_again_keeps_the_account(client, world, db_session):
    _delete(client, world["z"])
    res = client.post("/auth/login", json={"username": NAME, "password": PASSWORD})
    assert res.status_code == 200
    assert res.json()["deletion_cancelled"] is True
    db_session.refresh(world["zelda"])
    assert world["zelda"].deletion_requested_at is None
    assert erase_due_accounts(db_session) == 0
    shown = [p["text"] for p in client.get("/posts/algo", headers=world["a"]).json()["posts"]]
    assert "mine, all mine" in shown


def test_nothing_is_erased_before_the_30_days(client, world, db_session):
    _delete(client, world["z"])
    assert erase_due_accounts(db_session) == 0
    db_session.refresh(world["zelda"])
    assert world["zelda"].username == NAME


def test_after_30_days_no_trace_of_the_person_is_left(client, world, db_session):
    zelda, ann = world["zelda"], world["ann"]
    uid = zelda.id
    _delete(client, world["z"])
    assert _due(db_session, zelda) == 1
    db_session.expire_all()

    # Every place the map erases or detaches holds nothing of hers.
    for place in PLACES:
        if place.action != Action.KEEP:
            column = Base.metadata.tables[place.table].c[place.column]
            left = db_session.execute(select(column).where(column == uid)).all()
            assert not left, place

    # Her name and email are nowhere in any text column of any table.
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if isinstance(column.type, String) or column.type.python_type in (dict, list, str):
                found = db_session.execute(
                    select(column).where(
                        cast(column, String).like(f"%{NAME}%")
                        | cast(column, String).like("%zelda.quits%")
                    )
                ).all()
                assert not found, (table.name, column.name)

    # The account is an empty shell: it can't sign in, and says nothing about her.
    shell = db_session.get(User, uid)
    assert (
        shell.deleted_at and shell.email is None and shell.bio is None and shell.birthdate is None
    )
    assert (
        client.post("/auth/login", json={"username": NAME, "password": PASSWORD}).status_code == 401
    )

    # Ann's things survive, and her post's counts no longer include Zelda.
    _, _, anns, reply = world["posts"]
    db_session.refresh(anns)
    assert (anns.likes, anns.laughs, anns.saves, anns.shares, anns.reposts) == (0, 0, 0, 0, 0)
    kept_reply = db_session.get(PostModel, reply.id)
    assert kept_reply is not None and kept_reply.parent_post_id is None
    assert db_session.get(User, ann.id).username == "ann"
    assert db_session.execute(text("select count(*) from blog_views")).scalar() == 0


def test_the_export_holds_her_data_and_no_secrets(client, world):
    res = client.post("/auth/export", json={"password": PASSWORD}, headers=world["z"])
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(res.content))
    names = archive.namelist()
    assert "README.txt" in names and "account.json" in names
    account = json.loads(archive.read("account.json"))[0]
    assert account["username"] == NAME and account["email"] == EMAIL
    everything = b"".join(archive.read(n) for n in names).decode()
    assert "password_hash" not in everything and "token_hash" not in everything
    posts = [row["text"] for row in json.loads(archive.read("posts__user_id.json"))]
    assert sorted(posts) == ["mine, all mine", "unsent thoughts"]
    assert "ann's post" not in json.dumps(json.loads(archive.read("posts__user_id.json")))


def test_the_export_needs_the_password(client, world):
    res = client.post("/auth/export", json={"password": "nope"}, headers=world["z"])
    assert res.status_code == 400
