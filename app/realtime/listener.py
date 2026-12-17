"""Hear events from every server process: LISTEN on the bus's channel.

A daemon thread holds one dedicated Postgres connection (outside the pool)
and hands each notification to this process's hub. If the connection
drops it reconnects with a growing pause.
"""

import json
import logging
import select
import threading
import time

import psycopg2
import psycopg2.extensions

from app.common.constants import DB_CONNECT_TIMEOUT_SECONDS
from app.common.db import engine

from .bus import LISTEN_STATEMENT
from .hub import hub

logger = logging.getLogger(__name__)

POLL_SECONDS = 5.0
MAX_BACKOFF_SECONDS = 30.0


class Listener:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        if engine.dialect.name != "postgresql":
            return False
        self._thread = threading.Thread(target=self._run, name="realtime-listener", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def _connect(self) -> "psycopg2.extensions.connection":
        args = engine.url.translate_connect_args(username="user", database="dbname")
        conn = psycopg2.connect(**args, connect_timeout=DB_CONNECT_TIMEOUT_SECONDS)
        conn.set_isolation_level(psycopg2.extensions.ISOLATION_LEVEL_AUTOCOMMIT)
        with conn.cursor() as cur:
            cur.execute(LISTEN_STATEMENT)
        return conn

    def _run(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            try:
                conn = self._connect()
                backoff = 1.0
                while not self._stop.is_set():
                    if select.select([conn], [], [], POLL_SECONDS) == ([], [], []):
                        continue
                    conn.poll()
                    while conn.notifies:
                        note = conn.notifies.pop(0)
                        try:
                            hub.deliver_threadsafe(json.loads(note.payload))
                        except (ValueError, KeyError):
                            logger.warning("realtime.bad_payload")
            except Exception:
                logger.exception("realtime.listener_error")
                time.sleep(backoff)
                backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)


listener = Listener()
