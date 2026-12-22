"""Tests for app/learning/looking_back.py, through /learning/looking-back."""

import time

from app.learning.constants import DAY
from app.learning.models import Call


def _settled_calls(db, user, confidence, outcomes):
    now = int(time.time())
    db.add_all(
        Call(
            user_id=user.id,
            text=f"call {i}",
            confidence=confidence,
            created_at=now,
            due_at=now,
            settled_at=now - i,
            outcome=outcome,
        )  # fmt: skip
        for i, outcome in enumerate(outcomes)
    )
    db.commit()


def test_what_came_back_and_what_stuck(client, reader, create_post, author):
    _, headers = reader
    for text, question, result in [("first", "q1", "got_it"), ("second", None, "not_yet")]:
        post = create_post(author, text=text)
        card = client.post(
            "/learning/cards", json={"post_id": post.id, "question": question}, headers=headers
        ).json()
        client.post(
            f"/learning/cards/{card['id']}/answer", json={"result": result}, headers=headers
        )
    back = client.get("/learning/looking-back", headers=headers).json()
    assert sorted(item["excerpt"] for item in back["came_back"]) == ["first", "second"]
    assert [(item["excerpt"], item["question"]) for item in back["stuck"]] == [("first", "q1")]
    assert back["calibration"] is None


def test_calibration_once_ten_calls_are_settled(client, db_session, reader):
    user, headers = reader
    _settled_calls(db_session, user, "pretty_sure", ["happened"] * 7 + ["didnt"] * 3)
    back = client.get("/learning/looking-back", headers=headers).json()
    assert back["calibration"] == {"confidence": "pretty_sure", "happened": 7, "total": 10}
    assert len(back["settled"]) == 10


def test_old_settled_calls_count_for_calibration_but_arent_listed(client, db_session, reader):
    user, headers = reader
    _settled_calls(db_session, user, "maybe", ["happened"] * 10)
    db_session.query(Call).update({"settled_at": int(time.time()) - 60 * DAY})
    db_session.commit()
    back = client.get("/learning/looking-back", headers=headers).json()
    assert (back["settled"], back["calibration"]["total"]) == ([], 10)


def test_only_ever_your_own(client, db_session, reader, create_user, auth_header):
    user, _ = reader
    _settled_calls(db_session, user, "maybe", ["happened"] * 10)
    create_user(username="nosy")
    back = client.get("/learning/looking-back", headers=auth_header("nosy")).json()
    assert back == {"came_back": [], "stuck": [], "settled": [], "calibration": None}
