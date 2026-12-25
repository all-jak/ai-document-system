"""The way to the background workers: Celery with Redis in between."""

from __future__ import annotations

from uuid import UUID

from celery import Celery
from celery.schedules import crontab
from kombu.exceptions import ChannelError

from docintel.db.types import JobKind
from docintel.settings import Settings

RUN = "docintel.run"
RECOVER = "docintel.recover"
CLEAN_UP = "docintel.clean_up"
CONTROL = "control"
QUEUES = {
    JobKind.INSPECT: CONTROL,
    JobKind.FINISH: CONTROL,
    JobKind.READ: "pages",
    JobKind.SPLIT: "extract",
    JobKind.EXTRACT: "extract",
    JobKind.INDEX: "index",
}
"""Separate queues, so that each kind of work can have its own number of workers."""

LONGEST_TASK = 3700
"""Seconds after which a process that hangs is replaced."""
_DELIVERED_AGAIN_AFTER = 2 * LONGEST_TASK


def create_app(settings: Settings) -> Celery:
    app = Celery("docintel", broker=settings.redis_url)
    app.conf.update(
        # A message is only removed when its job is over, so a crash loses nothing.
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        task_ignore_result=True,
        task_serializer="json",
        accept_content=["json"],
        task_default_queue=CONTROL,
        task_time_limit=LONGEST_TASK,
        worker_max_memory_per_child=2_000_000,  # kilobytes
        worker_soft_shutdown_timeout=30,
        broker_connection_timeout=2,
        broker_connection_retry_on_startup=True,
        broker_transport_options={
            "queue_order_strategy": "priority",
            "priority_steps": [0, 3, 6, 9],
            "sep": ":",
            "visibility_timeout": _DELIVERED_AGAIN_AFTER,
            "socket_connect_timeout": 2,
            "socket_keepalive": True,
        },
        visibility_timeout=_DELIVERED_AGAIN_AFTER,
        task_publish_retry_policy={"max_retries": 1, "interval_start": 0.1},
        beat_schedule={
            "recover": {
                "task": RECOVER,
                "schedule": 30.0,
                "options": {"queue": CONTROL, "expires": 30},
            },
            "clean up": {
                "task": CLEAN_UP,
                "schedule": crontab(hour=3, minute=0),
                "options": {"queue": CONTROL, "expires": 3600},
            },
        },
    )
    return app


class CeleryQueue:
    def __init__(self, app: Celery) -> None:
        self._app = app

    def send(self, job_id: UUID, kind: JobKind, priority: int, delay: float) -> None:
        self._app.send_task(
            RUN,
            args=[str(job_id)],
            queue=QUEUES[kind],
            priority=priority,
            countdown=delay or None,
        )

    def is_empty(self, kind: JobKind) -> bool:
        with self._app.connection_for_write() as connection:
            queue = self._app.amqp.queues[QUEUES[kind]].bind(connection.default_channel)
            try:
                return queue.queue_declare(passive=True).message_count == 0
            except ChannelError:  # Redis has no such list, because nothing is in it
                return True
