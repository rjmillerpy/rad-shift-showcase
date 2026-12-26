"""Hourly tidying: close votes whose time is up, and delete what was promised to be deleted.

A deleted or removed message, or an ended chat, stays hidden for 30 days
and is then deleted for good, unless a report about it is still open. Every
read already hides these, so nothing depends on this running on time.
"""

import logging
import threading
from collections.abc import Callable

from sqlalchemy import exists, or_
from sqlalchemy.orm import Session, aliased

from app.admin.models import REPORT_STATUS_PENDING, Report
from app.common import db as database
from app.common.s3 import delete_public_object

from .access import now
from .age_sweep import keep_ages_apart
from .constants import KEEP_SECONDS
from .models import GroupChat, GroupMessage
from .votes import settle_due

logger = logging.getLogger(__name__)

EVERY_SECONDS = 3600
BATCH = 500


def purge_messages(db: Session) -> int:
    cutoff = now() - KEEP_SECONDS
    waiting = exists().where(
        Report.group_message_id == GroupMessage.id, Report.status == REPORT_STATUS_PENDING
    )
    rows = (
        db.query(GroupMessage.id, GroupMessage.image_url)
        .filter(or_(GroupMessage.deleted_at < cutoff, GroupMessage.removed_at < cutoff), ~waiting)
        .limit(BATCH)
        .all()
    )
    return _delete_messages(rows, db)


def _delete_messages(rows: list, db: Session) -> int:
    ids = [int(i) for i, _ in rows]
    if ids:
        db.query(GroupMessage).filter(GroupMessage.id.in_(ids)).delete(synchronize_session=False)
        db.commit()
        for _, url in rows:
            if url:
                delete_public_object(url)
    return len(ids)


def purge_chats(db: Session) -> int:
    """Ended chats, unless a chat forked from them still shows their history."""
    fork = aliased(GroupChat)
    waiting = exists().where(
        Report.group_chat_id == GroupChat.id, Report.status == REPORT_STATUS_PENDING
    )
    forked = exists().where(fork.forked_from == GroupChat.id)
    ids = [
        int(i)
        for (i,) in db.query(GroupChat.id)
        .filter(GroupChat.ended_at < now() - KEEP_SECONDS, ~waiting, ~forked)
        .limit(20)
    ]
    for chat_id in ids:
        while _delete_messages(
            db.query(GroupMessage.id, GroupMessage.image_url)
            .filter(GroupMessage.chat_id == chat_id)
            .limit(BATCH)
            .all(),
            db,
        ):
            pass
        db.query(GroupChat).filter(GroupChat.id == chat_id).delete(synchronize_session=False)
        db.commit()
    return len(ids)


def tidy(db: Session) -> None:
    settle_due(db)
    keep_ages_apart(db)
    purge_messages(db)
    purge_chats(db)


class Janitor:
    """A daemon thread; safe to run in several processes (each step is idempotent).
    Does this module's tidying, then any other domain's it was given."""

    def __init__(self, *others: Callable[[Session], None]) -> None:
        self._others = others
        self._stop = threading.Event()

    def start(self) -> None:
        self._stop = threading.Event()
        threading.Thread(
            target=self._run, args=(self._stop,), name="groups-janitor", daemon=True
        ).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self, stop: threading.Event) -> None:
        while not stop.wait(EVERY_SECONDS):
            for step in (tidy, *self._others):
                try:
                    with database.SessionLocal() as db:
                        step(db)
                except Exception:  # the next hour tries again
                    logger.exception("janitor.tidy_failed", extra={"step": step.__name__})
