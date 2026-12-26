"""The state of every step of processing, kept in PostgreSQL.

The queue only carries the id of a row in ``jobs``. Losing the queue loses no work,
and delivering an id twice does no harm, because a worker first has to claim the row.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol, Self
from uuid import UUID

import structlog
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, aliased

from docintel.db.models import Document, Job
from docintel.db.session import Database
from docintel.db.types import JobKind, JobStatus
from docintel.extraction.errors import AiError
from docintel.pipeline.errors import DocumentError
from docintel.services.meanings import NoMeanings
from docintel.settings import Settings

log = structlog.get_logger(__name__)

OPEN = (JobStatus.QUEUED, JobStatus.RUNNING)
CLAIMED_WITHIN = timedelta(minutes=1)
"""How long a worker may take from receiving a job to claiming it."""
LONGEST_PAUSE = 3600.0
"""Seconds that a job waits at most, whatever the AI provider asks for."""
WRITE_EVERY = 1.0
"""Seconds between two writes while a job goes on. Also how often progress moves."""


class Queue(Protocol):
    def send(self, job_id: UUID, kind: JobKind, priority: int, delay: float) -> None: ...

    def is_empty(self, kind: JobKind) -> bool: ...


class LeaseLost(Exception):
    """The job was given to another worker, cancelled or deleted. Its results are void."""


@dataclass(frozen=True)
class Lease:
    """One worker's right to do one job."""

    job_id: UUID
    attempt: int
    document_id: UUID
    run: int
    kind: JobKind
    payload: dict[str, Any]

    def document(self, session: Session) -> Document:
        """The document as it is now, for reading only."""
        document = session.get(Document, self.document_id)
        if document is None:
            raise LeaseLost
        return document

    def hold(self, session: Session) -> Document:
        """Lock the document until the end of the transaction, for writing results.

        Always the document first and the job second, so that two workers can't
        wait for each other.
        """
        document = session.get(
            Document, self.document_id, with_for_update=True, populate_existing=True
        )
        if document is None or not self.beat(session):
            raise LeaseLost
        return document

    def got_on(self, session: Session) -> None:
        """Say that something is stored that no other attempt has to repeat.

        What went wrong before no longer counts then.
        """
        session.execute(update(Job).where(Job.id == self.job_id).values(failures=0))

    def beat(self, session: Session) -> bool:
        """Show that the worker is alive. False if the job is no longer its own."""
        mine = session.scalar(
            update(Job)
            .where(
                Job.id == self.job_id,
                Job.status == JobStatus.RUNNING,
                Job.attempt == self.attempt,
            )
            .values(heartbeat_at=func.clock_timestamp())
            .returning(Job.id)
        )
        return mine is not None


@dataclass(frozen=True)
class Problem:
    """Why a job failed, in words for a person."""

    code: str
    message: str
    temporary: bool
    fatal: bool = False
    """Whether nothing else in the document can work either."""
    wait: float = 0
    """Seconds that have to pass at least before it is worth another try."""

    @classmethod
    def of(cls, error: Exception) -> Self:
        match error:
            case DocumentError():
                return cls(error.code, error.message, temporary=False)
            case AiError():
                return cls(
                    error.code, error.message, error.temporary, fatal=error.always, wait=error.wait
                )
            case NoMeanings():
                return cls(
                    "no_search_model",
                    "The model that compares meanings could not be loaded, so this document is "
                    "found by its words only.",
                    temporary=True,
                )
            case _:
                return cls("internal_error", "Something went wrong on our side.", temporary=True)


WORKER_LOST = Problem("worker_lost", "The worker stopped before it was finished.", temporary=True)


def claim(session: Session, job_id: UUID) -> Lease | None:
    """Take a waiting job. Nothing is returned if someone else was faster."""
    job = session.scalar(
        update(Job)
        .where(Job.id == job_id, Job.status == JobStatus.QUEUED)
        .values(
            status=JobStatus.RUNNING,
            attempt=Job.attempt + 1,
            started_at=func.clock_timestamp(),
            heartbeat_at=func.clock_timestamp(),
        )
        .returning(Job)
    )
    session.commit()
    if job is None:
        return None
    return Lease(job.id, job.attempt, job.document_id, job.run, job.kind, job.payload)


def postpone(job: Job, problem: Problem, settings: Settings, now: datetime) -> float:
    """Put a job back in line and return how many seconds it has to wait."""
    longest = settings.retry_delay_seconds * 2 ** (job.failures - 1)
    # Half of the pause is random, so that jobs that failed together don't return together.
    pause = longest * random.uniform(0.5, 1)  # noqa: S311
    delay = min(problem.wait, LONGEST_PAUSE) + pause
    job.status = JobStatus.QUEUED
    job.available_at = now + timedelta(seconds=delay)
    job.dispatched_at = None
    job.error_code, job.error_message = problem.code, problem.message
    return delay


def dispatch(database: Database, queue: Queue, document_id: UUID | None = None) -> int:
    """Put every waiting job that has not been sent yet on the queue.

    The rows are the outbox: they were committed together with the results they
    follow from, so a crash before this point only delays them.
    """
    unsent = select(Job).where(Job.status == JobStatus.QUEUED, Job.dispatched_at.is_(None))
    if document_id is not None:
        unsent = unsent.where(Job.document_id == document_id)
    unsent = unsent.order_by(Job.id).limit(1000).with_for_update(skip_locked=True)
    try:
        with database.session() as session, session.begin():
            now = session.scalar(select(func.now()))
            waiting = session.scalars(unsent).all()
            for job in waiting:
                delay = max(0.0, (job.available_at - now).total_seconds()) if now else 0.0
                queue.send(job.id, job.kind, job.priority, delay)
                job.dispatched_at = now
            return len(waiting)
    except Exception:
        log.exception("dispatch_failed")
        return 0


def forgotten(session: Session, settings: Settings) -> list[Lease]:
    """Running jobs that have shown no sign of life for too long."""
    silent_since = func.now() - timedelta(seconds=settings.stalled_after_seconds)
    stalled = session.scalars(
        select(Job)
        .where(Job.status == JobStatus.RUNNING, Job.heartbeat_at < silent_since)
        .with_for_update(skip_locked=True)  # a locked row has a worker that is writing
    ).all()
    return [
        Lease(job.id, job.attempt, job.document_id, job.run, job.kind, job.payload)
        for job in stalled
    ]


def send_again(session: Session, queue: Queue) -> None:
    """Mark jobs as unsent that the queue has lost.

    They still wait although the queue is empty, or although a job is running that was sent
    after them and is no more urgent. If one was not lost after all, it is sent twice, and
    the second time nobody can claim it.
    """
    a_moment_ago = func.now() - CLAIMED_WITHIN
    later = aliased(Job)
    overtaken = (
        select(later.id)
        .where(
            later.status == JobStatus.RUNNING,
            later.kind == Job.kind,
            later.priority >= Job.priority,
            later.dispatched_at > Job.dispatched_at,
        )
        .exists()
    )
    for kind in JobKind:
        lost = [
            Job.status == JobStatus.QUEUED,
            Job.kind == kind,
            Job.dispatched_at < a_moment_ago,
            Job.available_at < a_moment_ago,
        ]
        if not queue.is_empty(kind):
            lost.append(overtaken)
        session.execute(update(Job).where(*lost).values(dispatched_at=None))


def cancel(session: Session, document_id: UUID) -> None:
    session.execute(
        update(Job)
        .where(Job.document_id == document_id, Job.status.in_(OPEN))
        .values(status=JobStatus.CANCELLED, finished_at=func.now())
    )


def is_last(session: Session, lease: Lease) -> bool:
    """Whether no other job of the same stage is still open."""
    others = select(Job.id).where(
        Job.document_id == lease.document_id,
        Job.run == lease.run,
        Job.kind == lease.kind,
        Job.id != lease.job_id,
        or_(*(Job.status == status for status in OPEN)),
    )
    return session.scalar(others.limit(1)) is None
