"""On Postgres, live events go out as NOTIFY on the committing session's own connection.

Taking a second pooled connection for them while the request held its first
could leave every request waiting on a connection another one held (load test,
2026-12-21). NOTIFY is transactional, so sending it before the commit still
means it is heard only if the commit happens.
"""

import pytest

from app.common.db import SessionLocal
from app.realtime import bus


@pytest.fixture()
def as_postgres(monkeypatch):
    sent = []
    monkeypatch.setattr(bus, "_is_postgres", lambda session: True)
    monkeypatch.setattr(bus, "_notify", lambda conn, items: sent.append((conn, list(items))))
    monkeypatch.setattr(bus.hub, "deliver_threadsafe", lambda item: sent.append(("hub", item)))
    return sent


def test_the_event_goes_out_before_commit_on_the_sessions_own_connection(as_postgres):
    db = SessionLocal()
    try:
        bus.publish(db, [7], {"type": "dm", "conversation_id": 1})
        own = db.connection()
        db.commit()
    finally:
        db.close()
    assert len(as_postgres) == 1
    conn, items = as_postgres[0]
    assert conn is own
    assert items == [{"u": [7], "e": {"type": "dm", "conversation_id": 1}}]


def test_a_rollback_sends_nothing(as_postgres):
    db = SessionLocal()
    try:
        bus.publish(db, [7], {"type": "dm", "conversation_id": 1})
        db.rollback()
        db.commit()
    finally:
        db.close()
    assert as_postgres == []


def test_a_commit_with_nothing_queued_sends_nothing(as_postgres):
    db = SessionLocal()
    try:
        db.connection()
        db.commit()
    finally:
        db.close()
    assert as_postgres == []
