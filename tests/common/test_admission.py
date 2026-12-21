"""Admission control (app/common/admission.py): no more requests in than database connections."""

import json

import anyio
import pytest

from app.common import admission
from app.common.admission import AdmissionMiddleware
from app.common.constants import DB_POOL_OVERFLOW, DB_POOL_RESERVE, DB_POOL_SIZE

pytestmark = pytest.mark.anyio


@pytest.fixture()
def anyio_backend():
    return "asyncio"


class Held:
    """An app whose requests stay in until released, counting how many are in at once."""

    def __init__(self) -> None:
        self.inside = 0
        self.most = 0
        self.release = anyio.Event()

    async def __call__(self, scope, receive, send):
        self.inside += 1
        self.most = max(self.most, self.inside)
        try:
            await self.release.wait()
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})
        finally:
            self.inside -= 1


async def _call(app, path="/posts/algo", kind="http"):
    sent = []

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    await app({"type": kind, "path": path, "headers": []}, receive, send)
    return sent


def _status(sent):
    return next(m["status"] for m in sent if m["type"] == "http.response.start")


def test_the_default_leaves_the_reserve_for_work_outside_requests():
    assert admission.default_limit() == DB_POOL_SIZE + DB_POOL_OVERFLOW - DB_POOL_RESERVE


async def test_no_more_than_the_limit_are_in_at_once_and_the_rest_wait_their_turn():
    inner = Held()
    app = AdmissionMiddleware(inner, limit=2, max_wait=5)
    results = []

    async def one():
        results.append(_status(await _call(app)))

    async with anyio.create_task_group() as tg:
        for _ in range(5):
            tg.start_soon(one)
        await anyio.wait_all_tasks_blocked()
        assert inner.inside == 2
        inner.release.set()
    assert inner.most == 2
    assert results == [200] * 5


async def test_a_request_that_waits_too_long_gets_a_503_with_retry_after():
    inner = Held()
    app = AdmissionMiddleware(inner, limit=1, max_wait=0.05)
    async with anyio.create_task_group() as tg:
        tg.start_soon(_call, app)
        await anyio.wait_all_tasks_blocked()
        sent = await _call(app)
        inner.release.set()
    start = sent[0]
    assert start["status"] == 503
    headers = dict(start["headers"])
    assert headers[b"retry-after"] == b"5"
    assert json.loads(sent[1]["body"]) == {"detail": admission.BUSY_DETAIL}


async def test_a_slot_is_given_back_when_the_request_ends_even_by_an_error():
    async def boom(scope, receive, send):
        raise RuntimeError("endpoint failed")

    app = AdmissionMiddleware(boom, limit=1, max_wait=0.05)
    for _ in range(3):
        with pytest.raises(RuntimeError):
            await _call(app)
    # Still admits: the three failures gave their slot back.
    assert app._semaphore().value == 1


@pytest.mark.parametrize("path", ["/health", "/health/live", "/metrics"])
async def test_health_and_metrics_are_answered_even_when_every_slot_is_taken(path):
    inner = Held()
    app = AdmissionMiddleware(inner, limit=1, max_wait=0.05)
    async with anyio.create_task_group() as tg:
        tg.start_soon(_call, app)
        await anyio.wait_all_tasks_blocked()
        tg.start_soon(_call, app, path)
        await anyio.wait_all_tasks_blocked()
        assert inner.inside == 2  # the exempt request went straight in
        inner.release.set()


async def test_a_path_that_only_starts_like_an_exempt_one_is_still_counted():
    assert not admission._exempt("/healthcheck-spoof")
    assert admission._exempt("/health")


async def test_live_sockets_are_not_counted():
    seen = []

    async def socket_app(scope, receive, send):
        seen.append(scope["type"])

    app = AdmissionMiddleware(socket_app, limit=1, max_wait=0.05)
    await app._semaphore().acquire()  # every slot taken
    await _call(app, "/realtime/ws", kind="websocket")
    assert seen == ["websocket"]


def test_the_app_queues_requests_inside_cors_and_the_request_log(client):
    from app.main import app

    names = [m.cls.__name__ for m in app.user_middleware]
    # user_middleware lists outermost first.
    assert names[-1] == "AdmissionMiddleware"
    assert names.index("CORSMiddleware") < names.index("AdmissionMiddleware")
