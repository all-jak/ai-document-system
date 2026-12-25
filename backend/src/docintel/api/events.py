"""Progress for open browsers, as server-sent events."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import structlog
from fastapi.sse import ServerSentEvent
from redis.asyncio import Redis
from redis.exceptions import RedisError

from docintel.live import CHANNEL

log = structlog.get_logger(__name__)

READY = ServerSentEvent(event="ready", raw_data="ready")
"""From here on nothing is missed. The page asks for the current state when it gets this."""
UNREAD = 500
"""Messages kept for a browser that is slower than the workers."""

type Inbox = asyncio.Queue[ServerSentEvent]


class Hub:
    """Passes the messages of the workers on to every browser, over one Redis connection."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._inboxes: set[Inbox] = set()
        self._relay: asyncio.Task[None] | None = None
        self._connected = False

    @asynccontextmanager
    async def listen(self) -> AsyncGenerator[Inbox]:
        inbox: Inbox = asyncio.Queue(UNREAD)
        if self._connected:
            inbox.put_nowait(READY)
        self._inboxes.add(inbox)
        if self._relay is None:
            self._relay = asyncio.create_task(self._pass_on())
        try:
            yield inbox
        finally:
            self._inboxes.discard(inbox)

    async def close(self) -> None:
        if self._relay:
            self._relay.cancel()
            await asyncio.gather(self._relay, return_exceptions=True)
            self._relay = None

    async def _pass_on(self) -> None:
        pause = 1.0
        while True:
            try:
                async with (
                    Redis.from_url(
                        self._url, socket_connect_timeout=2, socket_keepalive=True
                    ) as client,
                    client.pubsub() as channel,
                ):
                    await channel.subscribe(CHANNEL)
                    async for message in channel.listen():
                        if message["type"] == "subscribe":
                            self._connected, pause = True, 1.0
                            self._send(READY)
                        elif message["type"] == "message":
                            self._send(ServerSentEvent(raw_data=message["data"].decode()))
            except RedisError as error:
                log.warning("live_channel_lost", reason=str(error))
            self._connected = False
            await asyncio.sleep(pause)
            pause = min(pause * 2, 30)

    def _send(self, event: ServerSentEvent) -> None:
        for inbox in self._inboxes:
            if inbox.full():
                # Too far behind to catch up. Asking for everything once is less work.
                while not inbox.empty():
                    inbox.get_nowait()
                inbox.put_nowait(READY)
            else:
                inbox.put_nowait(event)
