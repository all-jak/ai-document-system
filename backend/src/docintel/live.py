"""Progress messages from the workers to open browsers, by way of Redis."""

from __future__ import annotations

import json
from typing import Any

import redis
import structlog

log = structlog.get_logger(__name__)

CHANNEL = "docintel:events"


class RedisLive:
    def __init__(self, url: str) -> None:
        self._client = redis.Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)

    def publish(self, message: dict[str, Any]) -> None:
        """Browsers also ask for the state now and then, so a lost message is no problem."""
        try:
            self._client.publish(CHANNEL, json.dumps(message))
        except redis.RedisError as error:
            log.warning("live_message_lost", reason=str(error))
