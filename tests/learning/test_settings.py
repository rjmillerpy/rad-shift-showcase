"""Tests for app/learning/settings.py, through /learning/settings and /history."""

import time

from app.learning.models import Call, RecallAnswer, RecallCard


def test_both_on_by_default(client, reader):
    _, headers = reader
    assert client.get("/learning/settings", headers=headers).json() == {
        "recall_on": True,
        "record_activity": True,
    }


def test_settings_are_kept(client, reader):
    _, headers = reader
    body = {"recall_on": False, "record_activity": False}
    assert client.put("/learning/settings", json=body, headers=headers).json() == body
    assert client.get("/learning/settings", headers=headers).json() == body


def test_deleting_history_keeps_cards_and_open_calls(client, db_session, reader, post):
    user, headers = reader
    now = int(time.time())
    db_session.add_all(
        [
            RecallCard(user_id=user.id, post_id=post.id, created_at=now, due_at=now),
            RecallAnswer(user_id=user.id, post_id=post.id, result="got_it", at=now),
            Call(user_id=user.id, text="open", created_at=now, due_at=now + 99),
            Call(
                user_id=user.id,
                text="done",
                created_at=now,
                due_at=now,
                settled_at=now,
                outcome="happened",
            ),
        ]
    )
    db_session.commit()
    assert client.delete("/learning/history", headers=headers).status_code == 204
    assert db_session.query(RecallAnswer).count() == 0
    assert [c.text for c in db_session.query(Call)] == ["open"]
    assert db_session.query(RecallCard).count() == 1
