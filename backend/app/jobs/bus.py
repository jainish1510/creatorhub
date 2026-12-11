from __future__ import annotations

import asyncio
import threading


class EventBus:
    """Fan-out of job/system events to WebSocket clients. publish() is safe from any thread."""

    def __init__(self):
        self._clients: set[asyncio.Queue] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=2000)
        with self._lock:
            self._clients.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._clients.discard(q)

    @property
    def n_clients(self) -> int:
        return len(self._clients)

    def publish(self, event: dict) -> None:
        loop = self._loop
        if not loop or not self._clients:
            return

        def _put():
            for q in list(self._clients):
                try:
                    q.put_nowait(event)
                except asyncio.QueueFull:
                    pass

        try:
            loop.call_soon_threadsafe(_put)
        except RuntimeError:
            pass


bus = EventBus()
