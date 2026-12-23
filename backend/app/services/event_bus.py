from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import AsyncGenerator
import json


class EventBus:
    """Lightweight in-process SSE pub/sub hub keyed by channel (e.g. 'task:xxx', 'summary:yyy')."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)

    def publish(self, channel: str, event_type: str, data: dict) -> None:
        queues = list(self._subscribers.get(channel, ()))
        if not queues:
            return
        message = {"event": event_type, "data": data}
        for q in queues:
            try:
                q.put_nowait(message)
            except asyncio.QueueFull:
                # Drop oldest item if subscriber is lagging
                try:
                    q.get_nowait()
                    q.put_nowait(message)
                except Exception:
                    pass

    async def subscribe(self, channel: str, *, heartbeat_sec: float = 15.0) -> AsyncGenerator[str, None]:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers[channel].add(q)
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=heartbeat_sec)
                    ev = msg["event"]
                    payload = json.dumps(msg["data"], ensure_ascii=False)
                    yield f"event: {ev}\ndata: {payload}\n\n"
                    if ev in ("done", "error", "cancelled"):
                        break
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            self._subscribers[channel].discard(q)
            if not self._subscribers[channel]:
                self._subscribers.pop(channel, None)


event_bus = EventBus()
