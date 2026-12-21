"""The moderation log as a hash chain, so a changed or missing record shows.

Each admin_actions row stores the hash of the row before it and its own:
entry_hash = sha256(prev_hash + the row's fields). Rewriting, removing or
reordering any past row changes every hash after it. The latest hash (the
head) and the count are on the public transparency report: anyone who notes
them can later hold RadShift to that history, and an auditor with the rows
can recompute the chain (verify()).

Hashes are set as rows are inserted (a mapper event), whoever inserts them.
On Postgres an advisory lock makes inserts take turns, so two moderators
acting at once can't fork the chain.
"""

import hashlib
import json
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapper, Session

from app.admin.models import AdminAction

GENESIS = "0" * 64
_HEAD_KEY = "admin_actions_chain_head"
_LOCK_ID = 7_302_514_901  # any constant; it names this chain's lock

FIELDS = (
    "admin_user_id",
    "action_type",
    "target_type",
    "target_id",
    "reason",
    "affected_user_id",
    "rule",
    "action_metadata",
    "unix_timestamp",
)


def entry_hash(prev_hash: str, fields: dict[str, Any]) -> str:
    body = json.dumps(
        {name: fields.get(name) for name in FIELDS},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256((prev_hash + body).encode("utf-8")).hexdigest()


def _fields(action: AdminAction) -> dict[str, Any]:
    return {name: getattr(action, name) for name in FIELDS}


def _head(connection: Connection) -> str:
    if _HEAD_KEY not in connection.info:
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _LOCK_ID})
        last = connection.execute(
            text("SELECT entry_hash FROM admin_actions ORDER BY id DESC LIMIT 1")
        ).scalar()
        connection.info[_HEAD_KEY] = last or GENESIS
    return str(connection.info[_HEAD_KEY])


@event.listens_for(AdminAction, "before_insert")
def _chain(_mapper: Mapper, connection: Connection, action: AdminAction) -> None:
    prev = _head(connection)
    action.prev_hash = prev
    action.entry_hash = entry_hash(prev, _fields(action))
    connection.info[_HEAD_KEY] = action.entry_hash


@event.listens_for(Session, "after_flush")
def _forget_head(session: Session, _context: Any) -> None:
    # The next flush reads the head again: another transaction may have added rows.
    if session.in_transaction():
        session.connection().info.pop(_HEAD_KEY, None)


def head(db: Session) -> tuple[int, str]:
    """How many records, and the latest hash."""
    count = db.query(AdminAction).count()
    last = db.query(AdminAction.entry_hash).order_by(AdminAction.id.desc()).limit(1).scalar()
    return count, last or GENESIS


def code_at(db: Session, number: int) -> str | None:
    """The hash of record `number` (1 = the first), for checking a code noted earlier."""
    if number < 1:
        return None
    row = (
        db.query(AdminAction.entry_hash).order_by(AdminAction.id).offset(number - 1).limit(1)
    ).scalar()
    return str(row) if row else None


def verify(db: Session) -> int | None:
    """The id of the first record that doesn't fit the chain, or None if it's whole."""
    prev = GENESIS
    for action in db.query(AdminAction).order_by(AdminAction.id).yield_per(500):
        if action.prev_hash != prev or action.entry_hash != entry_hash(prev, _fields(action)):
            return int(action.id)
        prev = str(action.entry_hash)
    return None
