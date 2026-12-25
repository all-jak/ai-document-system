"""The background workers: ``celery -A docintel.worker worker -Q pages``.

Run at least one worker for each queue, and one ``celery -A docintel.worker beat``,
which looks after jobs that were lost on the way.
"""

from __future__ import annotations

import threading
import time
from uuid import UUID

from celery.exceptions import Reject
from celery.signals import setup_logging
from sqlalchemy.exc import InterfaceError, OperationalError

from docintel.logs import configure_logging
from docintel.processing.queue import CLEAN_UP, RECOVER, RUN, create_app
from docintel.processing.runner import Runner
from docintel.runtime import Runtime
from docintel.settings import get_settings

app = create_app(get_settings())

PAUSE = 5.0
"""Seconds before a job goes back in line that could not be started."""

_runner: Runner | None = None
_starting = threading.Lock()


def prepared() -> Runner | None:
    return _runner


def runner() -> Runner:
    """Created with the first job, because connections must not be shared after a fork."""
    global _runner
    with _starting:
        if _runner is None:
            _runner = Runner(Runtime.connect(get_settings()))
        return _runner


@app.task(name=RUN)
def run(job_id: str) -> None:
    try:
        runner().run(UUID(job_id))
    except (OperationalError, InterfaceError) as error:
        # The database can't be reached. Without this, the message would count as dealt with.
        time.sleep(PAUSE)
        raise Reject(error, requeue=True) from error


@app.task(name=RECOVER)
def recover() -> None:
    runner().recover()


@app.task(name=CLEAN_UP)
def clean_up() -> None:
    runner().clean_up()


@setup_logging.connect
def _set_up_logging(**_: object) -> None:
    configure_logging(get_settings())
