"""Publish live events, delivered only once the change they announce is saved.

publish() queues an event on the database session. On Postgres the queue
goes out as NOTIFY on the session's own connection just before it commits:
Postgres delivers a NOTIFY only when its transaction commits, so every
server process hears it then (see listener.py), and a rollback drops it.
Using the session's own connection matters: taking a second one from the
pool while the request holds its first can leave every request waiting for
a connection held by another (load test, 2026-12-21). On other databases
(tests) the queue goes straight to this process's sockets after the commit.
Either way nobody is told about a message or notification that was never
saved.

Events carry ids and kinds, never message text: clients fetch the rest
through the API, which checks who may see it. NOTIFY payloads must stay
under 8000 bytes.
"""

import json
import logging
from collections.abc import Iterable
from typing import Any

from sqlalchemy import Connection, event, text
from sqlalchemy.orm import Session, SessionTransaction

from .hub import hub

logger = logging.getLogger(__name__)

CHANNEL = "radshift_events"
# LISTEN takes no bind parameters, so the statement is spelled out whole.
LISTEN_STATEMENT = "LISTEN radshift_events"
MAX_PAYLOAD_BYTES = 7_900
_PENDING = "realtime_pending"


def publish(db: Session, user_ids: Iterable[int], payload: dict[str, Any]) -> None:
    """Queue an event for these users; it goes out when `db` commits."""
    users = sorted({int(u) for u in user_ids})
    if users:
        # Begin the session's transaction if nothing has yet: otherwise a
        # rollback() before any SQL is a no-op that fires no event, and this
        # event would go out with whatever commits next.
        if db.get_transaction() is None:
            db.begin()
        db.info.setdefault(_PENDING, []).append({"u": users, "e": payload})


def _is_postgres(session: Session) -> bool:
    return session.get_bind().engine.dialect.name == "postgresql"


def _notify(conn: Connection, items: list[dict[str, Any]]) -> None:
    for item in items:
        body = json.dumps(item, separators=(",", ":"))
        if len(body.encode()) > MAX_PAYLOAD_BYTES:
            logger.warning("realtime.payload_too_large", extra={"type": item["e"].get("type")})
            continue
        conn.execute(text("SELECT pg_notify(:channel, :body)"), {"channel": CHANNEL, "body": body})


@event.listens_for(Session, "before_commit")
def _before_commit(session: Session) -> None:
    if not session.info.get(_PENDING) or not _is_postgres(session):
        return
    # Flush first: an event queued by code that runs during the flush still
    # goes out with this commit.
    session.flush()
    items = session.info.pop(_PENDING, None)
    if items:
        _notify(session.connection(), items)


@event.listens_for(Session, "after_commit")
def _after_commit(session: Session) -> None:
    items = session.info.pop(_PENDING, None)
    if not items:
        return
    if _is_postgres(session):
        # Queued after before_commit ran, which nothing in the app does: say
        # so rather than take a second connection here.
        logger.warning("realtime.queued_too_late", extra={"count": len(items)})
        return
    for item in items:
        hub.deliver_threadsafe(item)


@event.listens_for(Session, "after_soft_rollback")
def _after_rollback(session: Session, previous_transaction: SessionTransaction) -> None:
    # "soft": fires when the session's transaction rolls back, even if no SQL
    # ran (publish() makes sure there is one). Plain after_rollback needs a
    # database transaction, so it would miss that case.
    if previous_transaction.parent is None:
        session.info.pop(_PENDING, None)
