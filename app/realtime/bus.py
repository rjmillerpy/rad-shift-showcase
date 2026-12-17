"""Publish live events, delivered only once the change they announce is saved.

publish() queues an event on the database session. When that session
commits, the queue goes out: through Postgres NOTIFY (so every server
process hears it, see listener.py), or straight to this process's sockets
when the database isn't Postgres (tests). A rollback drops the queue, so
nobody is told about a message or notification that was never saved.

Events carry ids and kinds, never message text: clients fetch the rest
through the API, which checks who may see it. NOTIFY payloads must stay
under 8000 bytes.
"""

import json
import logging
from collections.abc import Iterable
from typing import Any

from sqlalchemy import Engine, event, text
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


def _send(session: Session, items: list[dict[str, Any]]) -> None:
    engine: Engine = session.get_bind().engine
    if engine.dialect.name != "postgresql":
        for item in items:
            hub.deliver_threadsafe(item)
        return
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        for item in items:
            body = json.dumps(item, separators=(",", ":"))
            if len(body.encode()) > MAX_PAYLOAD_BYTES:
                logger.warning("realtime.payload_too_large", extra={"type": item["e"].get("type")})
                continue
            conn.execute(
                text("SELECT pg_notify(:channel, :body)"), {"channel": CHANNEL, "body": body}
            )


@event.listens_for(Session, "after_commit")
def _after_commit(session: Session) -> None:
    items = session.info.pop(_PENDING, None)
    if not items:
        return
    try:
        _send(session, items)
    except Exception:  # live updates are a nicety: the saved change stands
        logger.exception("realtime.publish_failed")


@event.listens_for(Session, "after_soft_rollback")
def _after_rollback(session: Session, previous_transaction: SessionTransaction) -> None:
    # "soft": fires when the session's transaction rolls back, even if no SQL
    # ran (publish() makes sure there is one). Plain after_rollback needs a
    # database transaction, so it would miss that case.
    if previous_transaction.parent is None:
        session.info.pop(_PENDING, None)
