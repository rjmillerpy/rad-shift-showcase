"""Admission control: no more requests use the database at once than it has connections.

Why (load test at the planned launch size, 2026-12-21): FastAPI runs a sync
endpoint in a worker thread (40 of them), then needs a worker thread again to
check the endpoint's response, while the request's session still holds its
connection (15 per process). At 150 readers all 40 threads were waiting for a
connection and every connection belonged to a request waiting for a thread:
nothing finished until the pool's 30 s timeout, over and over.

Letting at most `limit` requests in at once, with `limit` no larger than the
connections requests may use, means every admitted request can get its
connection, so the cycle can't form. The rest queue in order here, without a
thread or a connection, and a request that waits longer than `max_wait`
seconds gets a 503 with Retry-After instead of hanging.

Only HTTP requests are counted: live sockets hold a connection only for their
sign-in check, which DB_POOL_RESERVE leaves room for.
"""

import json
import math

import anyio
from starlette.types import ASGIApp, Receive, Scope, Send

from app.common.constants import (
    ADMISSION_MAX_WAIT_SECONDS,
    ADMISSION_RETRY_AFTER_SECONDS,
    DB_POOL_OVERFLOW,
    DB_POOL_RESERVE,
    DB_POOL_SIZE,
)

BUSY_DETAIL = "RadShift is busy right now. Please try again in a few seconds."
# Answered without touching the database, so never queued: the uptime check
# must see a busy server as up.
EXEMPT_PATHS = ("/health", "/metrics")


def default_limit() -> int:
    return max(1, DB_POOL_SIZE + DB_POOL_OVERFLOW - DB_POOL_RESERVE)


class AdmissionMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        limit: int | None = None,
        max_wait: float = ADMISSION_MAX_WAIT_SECONDS,
    ) -> None:
        self.app = app
        self.limit = limit or default_limit()
        self.max_wait = max_wait
        # Made on first use, inside the running event loop.
        self._slots: anyio.Semaphore | None = None

    def _semaphore(self) -> anyio.Semaphore:
        if self._slots is None:
            self._slots = anyio.Semaphore(self.limit, fast_acquire=True)
        return self._slots

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or _exempt(scope.get("path", "")):
            await self.app(scope, receive, send)
            return
        slots = self._semaphore()
        admitted = False
        # The timeout covers only the wait for a slot, never the request.
        # Cancellation lands only at an await, and none comes between taking
        # the slot and recording it, so a slot is never taken and lost.
        with anyio.move_on_after(self.max_wait):
            await slots.acquire()
            admitted = True
        if not admitted:
            await _busy(send)
            return
        try:
            await self.app(scope, receive, send)
        finally:
            slots.release()


def _exempt(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in EXEMPT_PATHS)


async def _busy(send: Send) -> None:
    body = json.dumps({"detail": BUSY_DETAIL}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 503,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"retry-after", str(math.ceil(ADMISSION_RETRY_AFTER_SECONDS)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
