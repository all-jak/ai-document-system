"""How often someone may ask, counted in Redis so that all servers count together."""

from __future__ import annotations

import time

import redis
import structlog

log = structlog.get_logger(__name__)

WINDOW = 60
WITHOUT_REDIS = 10
"""Seconds until Redis is tried again after an error."""


class Limiter:
    """Counts by the minute. Without Redis everything is let through.

    Being strict instead would turn an outage of Redis into one of the whole system.
    """

    def __init__(self, url: str) -> None:
        self._client = redis.Redis.from_url(url, socket_connect_timeout=0.5, socket_timeout=0.5)
        self._trusted_from = 0.0

    def take(self, key: str, most: int) -> int | None:
        """Count one request. Returns how many seconds to wait if it was one too many."""
        if time.monotonic() < self._trusted_from:
            return None
        name = f"docintel:limit:{key}"
        try:
            with self._client.pipeline() as steps:
                steps.incr(name)
                steps.expire(name, WINDOW, nx=True)
                steps.ttl(name)
                count, _, left = steps.execute()
        except redis.RedisError as error:
            self._trusted_from = time.monotonic() + WITHOUT_REDIS
            log.warning("limits_not_counted", reason=str(error))
            return None
        return max(1, left) if count > most else None

    def reachable(self) -> bool:
        try:
            return bool(self._client.ping())
        except redis.RedisError:
            return False

    def close(self) -> None:
        self._client.close()
