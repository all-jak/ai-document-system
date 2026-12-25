"""Numbers for Prometheus."""

from __future__ import annotations

from collections.abc import Iterator

from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.registry import Collector

from docintel.db.session import Database
from docintel.services import overview

_SECONDS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)


class Metrics:
    """One registry per app. Run one server process per container and scale those."""

    def __init__(self, database: Database) -> None:
        self._registry = CollectorRegistry()
        self._requests = Counter(
            "http_requests",
            "Requests that were answered.",
            ("method", "route", "status"),
            registry=self._registry,
        )
        self._seconds = Histogram(
            "http_request_duration_seconds",
            "Time until the answer was complete.",
            ("method", "route"),
            buckets=_SECONDS,
            registry=self._registry,
        )
        self._registry.register(_Work(database))

    def count(self, method: str, route: str, status: int, seconds: float) -> None:
        self._requests.labels(method, route, status).inc()
        self._seconds.labels(method, route).observe(seconds)

    def text(self) -> bytes:
        return generate_latest(self._registry)


class _Work(Collector):
    """Asks the database when the numbers are collected, so every server reports the same."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def describe(self) -> list[GaugeMetricFamily]:
        return []  # without this, registering would already ask the database

    def collect(self) -> Iterator[GaugeMetricFamily]:
        with self._database.session() as session:
            documents = overview.documents(session)
            jobs = overview.jobs(session)
            wait = overview.longest_wait(session)
        by_status = GaugeMetricFamily("docintel_documents", "Documents.", labels=["status"])
        for status, count in documents.items():
            by_status.add_metric([status], count)
        yield by_status
        by_kind = GaugeMetricFamily(
            "docintel_jobs", "Steps that wait, run or have failed.", labels=["kind", "status"]
        )
        for (kind, job_status), count in jobs.items():
            by_kind.add_metric([kind, job_status], count)
        yield by_kind
        yield GaugeMetricFamily(
            "docintel_oldest_waiting_job_seconds", "How long the oldest job waits.", value=wait
        )
