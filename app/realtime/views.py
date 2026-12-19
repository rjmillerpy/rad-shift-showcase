"""The live connection: /realtime/ws.

The browser opens the socket, then sends {"type": "auth", "token": ...}
within a few seconds (the token never goes in the URL, where logs would
keep it). The server checks it, then pushes events for that user. The
socket closes when the token expires; the client reconnects with a fresh
one. Clients send nothing else but pings.
"""

import asyncio
import contextlib
import json
import logging
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from app.auth.models import User
from app.common.auth_jwt import AuthJWT, AuthJWTException
from app.common.config import Config
from app.common.db import SessionLocal
from app.common.utils import is_suspended

from .hub import hub

logger = logging.getLogger(__name__)
realtime_router = APIRouter()

AUTH_TIMEOUT_SECONDS = 5
MAX_CLIENT_MESSAGE_BYTES = 4_096
CLOSE_POLICY = 1008  # policy violation (bad origin, token, or too many sockets)
CLOSE_EXPIRED = 4001  # the token ran out: reconnect with a fresh one


def _user_for(token: str) -> tuple[int, int] | None:
    """(user id, token expiry) for a good token of an active account."""
    try:
        claims = AuthJWT().get_raw_jwt(token)
    except AuthJWTException:
        return None
    with SessionLocal() as db:
        user = db.query(User).filter(User.username == claims.get("sub")).first()
        if user is None or is_suspended(user):
            return None
        return int(user.id), int(claims.get("exp", time.time()))


@realtime_router.websocket("/ws")
async def live(socket: WebSocket) -> None:
    origin = socket.headers.get("origin")
    if origin is not None and origin not in Config.ALLOWED_ORIGINS:
        await socket.close(code=CLOSE_POLICY)
        return
    await socket.accept()
    hub.bind_loop(asyncio.get_running_loop())
    try:
        first = await asyncio.wait_for(socket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS)
        message = json.loads(first) if len(first) <= MAX_CLIENT_MESSAGE_BYTES else {}
    except (TimeoutError, ValueError, WebSocketDisconnect):
        await _close(socket, CLOSE_POLICY)
        return
    found = None
    if message.get("type") == "auth":
        # Off the event loop: with every pooled connection busy, this lookup waits
        # for one, and on the loop it would stop the requests that would free it.
        found = await run_in_threadpool(_user_for, str(message.get("token", "")))
    if found is None:
        await _close(socket, CLOSE_POLICY)
        return
    user_id, expires_at = found
    if not hub.add(user_id, socket):
        await _close(socket, CLOSE_POLICY)
        return
    try:
        await socket.send_text(json.dumps({"type": "ready"}))
        await _serve(socket, expires_at)
    finally:
        hub.remove(user_id, socket)


async def _serve(socket: WebSocket, expires_at: int) -> None:
    while True:
        left = expires_at - time.time()
        if left <= 0:
            await _close(socket, CLOSE_EXPIRED)
            return
        try:
            text = await asyncio.wait_for(socket.receive_text(), timeout=left)
        except TimeoutError:
            continue
        except WebSocketDisconnect:
            return
        if len(text) > MAX_CLIENT_MESSAGE_BYTES:
            await _close(socket, CLOSE_POLICY)
            return
        if text == '{"type":"ping"}':
            await socket.send_text('{"type":"pong"}')


async def _close(socket: WebSocket, code: int) -> None:
    with contextlib.suppress(RuntimeError):  # already closed
        await socket.close(code=code)
