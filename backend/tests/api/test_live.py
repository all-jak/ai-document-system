import asyncio

import pytest
import redis

from docintel.api import events
from docintel.api.events import READY, Hub
from docintel.live import RedisLive

pytestmark = pytest.mark.services


async def soon(awaitable):
    return await asyncio.wait_for(awaitable, 10)


def test_every_browser_gets_every_message(redis_url):
    async def follow():
        hub = Hub(redis_url)
        async with hub.listen() as one:
            assert await soon(one.get()) is READY
            async with hub.listen() as other:
                assert await soon(other.get()) is READY
                await asyncio.to_thread(RedisLive(redis_url).publish, {"id": "1"})
                assert (await soon(one.get())).raw_data == '{"id": "1"}'
                assert (await soon(other.get())).raw_data == '{"id": "1"}'
        await hub.close()

    asyncio.run(follow())


def test_a_browser_that_is_too_slow_is_told_to_start_over(redis_url, monkeypatch):
    monkeypatch.setattr(events, "UNREAD", 3)

    async def follow():
        hub = Hub(redis_url)
        async with hub.listen() as slow, hub.listen() as quick:
            await soon(slow.get())
            await soon(quick.get())
            live = RedisLive(redis_url)
            for number in range(4):
                await asyncio.to_thread(live.publish, {"id": number})
                await soon(quick.get())
            assert slow.get_nowait() is READY
            assert slow.empty()
        await hub.close()

    asyncio.run(follow())


def test_the_connection_comes_back_and_says_so(redis_url):
    async def follow():
        hub = Hub(redis_url)
        async with hub.listen() as inbox:
            await soon(inbox.get())
            with redis.Redis.from_url(redis_url) as client:
                client.client_kill_filter(_type="pubsub")
            assert await soon(inbox.get()) is READY
        await hub.close()

    asyncio.run(follow())
