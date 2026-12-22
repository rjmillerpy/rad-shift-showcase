"""Reactions that say something, and save for later (Thinking-first, Phase 1)."""

import time

import pytest
from sqlalchemy.orm import Session

from app.posts.models import PostSave


@pytest.fixture()
def people(create_user, auth_header, create_post):
    users = {n: create_user(username=n) for n in ("ann", "ben", "cyd")}
    heads = {n: auth_header(n) for n in users}
    post = create_post(users["ann"], text="Library open on Sundays?")
    return users, heads, post


def _react(client, h, post_id, kind="fair_point", note=None):
    body = {"kind": kind} if note is None else {"kind": kind, "note": note}
    return client.put(f"/posts/react/{post_id}", json=body, headers=h)


def test_a_reaction_is_counted_and_shown_as_yours(client, people):
    _, heads, post = people
    res = _react(client, heads["ben"], post.id, "helpful")
    assert res.status_code == 200
    assert res.json() == {"reactions": {"helpful": 1}, "mine": "helpful"}
    seen = client.get(f"/posts/{post.id}", headers=heads["ben"]).json()["post"]
    assert (seen["reactions"], seen["my_reaction"]) == ({"helpful": 1}, "helpful")
    other = client.get(f"/posts/{post.id}", headers=heads["cyd"]).json()["post"]
    assert (other["reactions"], other["my_reaction"]) == ({"helpful": 1}, None)


def test_one_reaction_per_person_and_sending_again_changes_it(client, people):
    _, heads, post = people
    _react(client, heads["ben"], post.id, "helpful")
    res = _react(client, heads["ben"], post.id, "made_me_think", "ngl fair")
    assert res.json() == {"reactions": {"made_me_think": 1}, "mine": "made_me_think"}
    [entry] = client.get(f"/posts/{post.id}/reactions").json()["reactions"]
    assert (entry["username"], entry["kind"], entry["note"]) == ("ben", "made_me_think", "ngl fair")


def test_taking_it_back_removes_it(client, people):
    _, heads, post = people
    _react(client, heads["ben"], post.id)
    res = client.delete(f"/posts/react/{post.id}", headers=heads["ben"])
    assert res.json() == {"reactions": {}, "mine": None}
    assert client.get(f"/posts/{post.id}/reactions").json()["reactions"] == []


def test_unknown_kinds_long_notes_and_your_own_post_are_refused(client, people):
    _, heads, post = people
    assert _react(client, heads["ben"], post.id, "ratio").status_code == 422
    assert _react(client, heads["ben"], post.id, note="x" * 141).status_code == 422
    assert _react(client, heads["ann"], post.id).status_code == 400
    assert _react(client, heads["ben"], 999_999).status_code == 404
    assert client.put(f"/posts/react/{post.id}", json={"kind": "helpful"}).status_code == 401


def test_a_blank_note_is_no_note(client, people):
    _, heads, post = people
    _react(client, heads["ben"], post.id, note="   ")
    [entry] = client.get(f"/posts/{post.id}/reactions").json()["reactions"]
    assert entry["note"] is None


def test_reactions_notify_the_author_grouped(client, people):
    _, heads, post = people
    _react(client, heads["ben"], post.id)
    _react(client, heads["cyd"], post.id, "helpful")
    _react(client, heads["ben"], post.id, "helpful")  # a change, not a new notification
    got = client.get("/notifications", headers=heads["ann"]).json()
    [group] = got["groups"]
    assert (group["kind"], group["actor_count"]) == ("reaction", 2)


def test_blocked_people_cannot_react_and_are_not_listed(client, people):
    _, heads, post = people
    _react(client, heads["cyd"], post.id)
    client.post("/blocks/cyd", headers=heads["ann"])
    assert _react(client, heads["cyd"], post.id).status_code == 404
    assert client.get(f"/posts/{post.id}/reactions", headers=heads["ann"]).json()["reactions"] == []


def test_save_for_later_saves_and_comes_back_once(client, people, db_session: Session):
    users, heads, post = people
    res = client.put(f"/posts/save/{post.id}/later", headers=heads["ben"])
    assert res.status_code == 200
    body = res.json()
    assert body["saved"] and body["later"] and body["return_after"] > time.time() + 2 * 86400
    assert [p["id"] for p in client.get("/posts/saved", headers=heads["ben"]).json()["posts"]] == [
        post.id
    ]
    assert [
        p["id"] for p in client.get("/posts/saved/later", headers=heads["ben"]).json()["posts"]
    ] == [post.id]
    # Not due yet.
    assert client.post("/posts/saved/back", headers=heads["ben"]).json()["posts"] == []
    save = db_session.query(PostSave).filter_by(user_id=users["ben"].id, post_id=post.id).one()
    save.return_after = int(time.time()) - 1
    db_session.commit()
    back = client.post("/posts/saved/back", headers=heads["ben"]).json()["posts"]
    assert [p["id"] for p in back] == [post.id]
    # Once only; it stays a plain save.
    assert client.post("/posts/saved/back", headers=heads["ben"]).json()["posts"] == []
    assert client.get("/posts/saved/later", headers=heads["ben"]).json()["posts"] == []
    assert [p["id"] for p in client.get("/posts/saved", headers=heads["ben"]).json()["posts"]] == [
        post.id
    ]


def test_keep_in_saved_only(client, people):
    _, heads, post = people
    client.put(f"/posts/save/{post.id}/later", headers=heads["ben"])
    res = client.delete(f"/posts/save/{post.id}/later", headers=heads["ben"])
    assert res.json() == {"saved": True, "later": False, "return_after": None}
    assert client.get("/posts/saved/later", headers=heads["ben"]).json()["posts"] == []
    assert len(client.get("/posts/saved", headers=heads["ben"]).json()["posts"]) == 1


def test_save_for_later_on_an_already_saved_post_counts_once(client, people):
    _, heads, post = people
    client.post(f"/posts/save/{post.id}", headers=heads["ben"])
    client.put(f"/posts/save/{post.id}/later", headers=heads["ben"])
    assert client.get(f"/posts/{post.id}", headers=heads["ben"]).json()["post"]["saves"] == 1


def test_reacting_and_replying_feed_trending(client, people, published):
    from app.engagement.schema import PostEventType

    _, heads, post = people
    _react(client, heads["ben"], post.id)
    _react(client, heads["ben"], post.id, "helpful")  # a change: no second event
    client.delete(f"/posts/react/{post.id}", headers=heads["ben"])
    client.delete(f"/posts/react/{post.id}", headers=heads["ben"])  # nothing left: no event
    client.post(
        "/posts/add",
        data={"text": "maybe one sunday a month?", "post_metadata": "{}", "is_draft": "false",
              "parent_post_id": str(post.id), "is_reply": "true"},
        headers=heads["cyd"],
    )  # fmt: skip
    got = [(e.type, e.post_id) for e in published.events()]
    assert got[:2] == [(PostEventType.REACTED, post.id), (PostEventType.UNREACTED, post.id)]
    assert (PostEventType.REPLIED, post.id) in got
