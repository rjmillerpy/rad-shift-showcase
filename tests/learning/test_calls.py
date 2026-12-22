"""Tests for app/learning/calls.py, through /learning/calls."""

import time

import pytest

from app.learning.constants import ASK_LATER_SECONDS, DAY, MAX_CALL_HORIZON_SECONDS
from app.learning.models import Call


def _call(client, headers, **fields):
    body = {
        "text": "i think the footbridge reopens by march",
        "due_at": int(time.time()) + DAY,
    } | fields
    return client.post("/learning/calls", json=body, headers=headers)


def _past_due(db, call_id):
    db.query(Call).filter_by(id=call_id).update({"due_at": int(time.time()) - 60})
    db.commit()


def test_a_call_about_a_post_carries_its_excerpt(client, reader, post):
    _, headers = reader
    call = _call(client, headers, confidence="pretty_sure", post_id=post.id).json()
    assert (call["confidence"], call["post_id"], call["settled_at"]) == (
        "pretty_sure",
        post.id,
        None,
    )
    assert call["post_excerpt"].startswith("They dug up")


@pytest.mark.parametrize(
    ("offset", "status"),
    [(-60, 400), (MAX_CALL_HORIZON_SECONDS + DAY, 400), (DAY, 200)],
)
def test_due_date_must_be_in_the_next_two_years(client, reader, offset, status):
    _, headers = reader
    assert _call(client, headers, due_at=int(time.time()) + offset).status_code == status


@pytest.mark.parametrize("body", [{"text": ""}, {"confidence": "certain"}, {"text": "x" * 281}])
def test_bad_calls_are_refused(client, reader, body):
    _, headers = reader
    assert _call(client, headers, **body).status_code == 422


def test_lists_due_open_and_settled(client, db_session, reader):
    _, headers = reader
    due = _call(client, headers, text="due one").json()
    _past_due(db_session, due["id"])
    _call(client, headers, text="open one")
    done = _call(client, headers, text="settled one").json()
    client.post(
        f"/learning/calls/{done['id']}/settle",
        json={"outcome": "didnt", "note": "nope"},
        headers=headers,
    )
    calls = client.get("/learning/calls", headers=headers).json()
    assert [[c["text"] for c in calls[key]] for key in ("due", "open", "settled")] == [
        ["due one"],
        ["open one"],
        ["settled one"],
    ]
    assert (calls["settled"][0]["outcome"], calls["settled"][0]["note"]) == ("didnt", "nope")


def test_ask_me_later_pushes_it_a_week(client, db_session, reader):
    _, headers = reader
    call = _call(client, headers).json()
    _past_due(db_session, call["id"])
    later = client.post(
        f"/learning/calls/{call['id']}/settle", json={"outcome": "later"}, headers=headers
    ).json()
    assert later["settled_at"] is None
    assert later["due_at"] >= int(time.time()) + ASK_LATER_SECONDS - 5


def test_only_your_own_calls(client, reader, create_user, auth_header):
    _, headers = reader
    call = _call(client, headers).json()
    create_user(username="nosy")
    other = auth_header("nosy")
    assert client.delete(f"/learning/calls/{call['id']}", headers=other).status_code == 404
    assert client.delete(f"/learning/calls/{call['id']}", headers=headers).status_code == 204
