"""The sockets open on this server process, by user, and delivery to them.

Events reach here from the bus (bus.py): straight from Postgres NOTIFY in
production, so every server process gets every event and sends it to the
sockets it holds.
"""

import asyncio
import json
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)

MAX_SOCKETS_PER_USER = 5


class Hub:
    def __init__(self) -> None:
        self._sockets: dict[int, set[WebSocket]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def add(self, user_id: int, socket: WebSocket) -> bool:
        sockets = self._sockets.setdefault(user_id, set())
        if len(sockets) >= MAX_SOCKETS_PER_USER:
            return False
        sockets.add(socket)
        return True

    def remove(self, user_id: int, socket: WebSocket) -> None:
        sockets = self._sockets.get(user_id)
        if sockets is not None:
            sockets.discard(socket)
            if not sockets:
                del self._sockets[user_id]

    def count(self, user_id: int) -> int:
        return len(self._sockets.get(user_id, ()))

    async def deliver(self, payload: dict[str, Any]) -> None:
        """Send one bus payload ({"u": [user ids], "e": event}) to those users' sockets."""
        text = json.dumps(payload["e"], separators=(",", ":"))
        for user_id in payload.get("u", []):
            for socket in list(self._sockets.get(int(user_id), ())):
                try:
                    await socket.send_text(text)
                except Exception:  # a socket closing mid-send; its own handler cleans up
                    self.remove(int(user_id), socket)

    def deliver_threadsafe(self, payload: dict[str, Any]) -> None:
        """From any thread (the NOTIFY listener, a request's commit)."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(self.deliver(payload), loop)


hub = Hub()
