"""Doing one job from start to end: claim it, do the work, plan what follows."""

from __future__ import annotations

import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from uuid import UUID

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from structlog.contextvars import bound_contextvars

from docintel.db.models import Document, Job
from docintel.db.types import DocumentStatus, EventLevel, JobKind, JobStatus
from docintel.pipeline.errors import DocumentError
from docintel.processing import jobs, planning
from docintel.processing.jobs import WORKER_LOST, Lease, LeaseLost, Problem
from docintel.processing.steps import STEPS, leave_behind
from docintel.runtime import Runtime
from docintel.services import checks
from docintel.services.documents import clear_storage
from docintel.services.history import note
from docintel.services.indexing import forget_unused

log = structlog.get_logger(__name__)

LONGEST_JOB = 3600.0
"""Seconds after which a job stops counting as alive, in case it hangs."""
_DOING = {
    JobKind.INSPECT: "Opening the file",
    JobKind.READ: "Reading pages",
    JobKind.SPLIT: "Finding the invoices",
    JobKind.EXTRACT: "Extracting fields",
    JobKind.FINISH: "Checking the results",
    JobKind.INDEX: "Adding to search",
}


def _in_words(seconds: float) -> str:
    return f"{round(seconds / 60)} min" if seconds >= 120 else f"{max(round(seconds), 1)} s"


class Runner:
    def __init__(self, runtime: Runtime) -> None:
        self._runtime = runtime

    def run(self, job_id: UUID) -> None:
        with self._runtime.database.session() as session:
            lease = jobs.claim(session, job_id)
        if lease is None:
            return
        started = time.perf_counter()
        context = {"job": str(job_id), "document": str(lease.document_id), "kind": lease.kind}
        with bound_contextvars(**context, attempt=lease.attempt):
            self._mark_started(lease)
            try:
                self._work(lease)
            except LeaseLost:
                log.info("lease_lost")
                return
            log.info("job_done", seconds=round(time.perf_counter() - started, 3))
        self._runtime.dispatch(lease.document_id)

    def _work(self, lease: Lease) -> None:
        with self._alive(lease):
            try:
                STEPS[lease.kind](self._runtime, lease)
                self._complete(lease)
            except LeaseLost:
                raise
            except Exception as error:
                problem = Problem.of(error)
                log.warning(
                    "job_failed",
                    code=problem.code,
                    temporary=problem.temporary,
                    exc_info=problem.code == "internal_error",
                )
                self._failed(lease, problem)

    def _complete(self, lease: Lease) -> None:
        with self._runtime.database.session() as session, session.begin():
            document = lease.hold(session)
            self._close(session, lease, JobStatus.DONE)
            self._go_on(session, document, lease)
        self._runtime.announce(document)

    def _failed(self, lease: Lease, problem: Problem) -> None:
        settings = self._runtime.settings
        with self._runtime.database.session() as session, session.begin():
            if problem.fatal:
                checks.lock(session)
            document = lease.hold(session)
            job = session.get_one(Job, lease.job_id)
            job.failures += 1
            if problem.temporary and job.failures < settings.max_attempts:
                now = session.scalar(select(func.now())) or job.available_at
                delay = jobs.postpone(job, problem, settings, now)
                message = (
                    f"{_DOING[lease.kind]} did not work. {problem.message} "
                    f"Trying again in {_in_words(delay)}."
                )
                note(
                    session,
                    document,
                    lease.kind,
                    message,
                    level=EventLevel.WARNING,
                    code=problem.code,
                    attempt=lease.attempt,
                )
                return
            self._close(session, lease, JobStatus.FAILED, problem)
            if problem.fatal or lease.kind in (JobKind.INSPECT, JobKind.FINISH):
                planning.fail(session, document, lease.kind, problem.code, problem.message)
                if problem.fatal:  # what was found until then is there to be worked with
                    checks.check_records(session, document)
            else:
                message = f"{_DOING[lease.kind]} failed. {problem.message}"
                note(
                    session,
                    document,
                    lease.kind,
                    message,
                    level=EventLevel.ERROR,
                    code=problem.code,
                )
                leave_behind(session, lease, document, problem.message)
                self._go_on(session, document, lease)
        self._runtime.announce(document)

    def _go_on(self, session: Session, document: Document, lease: Lease) -> None:
        """Start the next stage once the last job of this one is over."""
        session.flush()
        if not jobs.is_last(session, lease):
            return
        if lease.kind is JobKind.INDEX and not self._any_failed(session, lease):
            document.indexed_at = session.scalar(select(func.clock_timestamp()))
        try:
            planning.advance(session, document, self._runtime.settings, after=lease.kind)
        except DocumentError as error:
            job = session.get_one(Job, lease.job_id)
            if job.status is JobStatus.DONE:
                # Its own work was done, but there is nothing in it to go on with.
                job.status = JobStatus.FAILED
                job.error_code, job.error_message = error.code, error.message
            planning.fail(session, document, lease.kind, error.code, error.message)

    def _any_failed(self, session: Session, lease: Lease) -> bool:
        failed = select(Job.id).where(
            Job.document_id == lease.document_id,
            Job.run == lease.run,
            Job.kind == lease.kind,
            Job.status == JobStatus.FAILED,
        )
        return session.scalar(failed.limit(1)) is not None

    def _close(
        self, session: Session, lease: Lease, status: JobStatus, problem: Problem | None = None
    ) -> None:
        job = session.get_one(Job, lease.job_id, populate_existing=True)
        job.status = status
        job.finished_at = session.scalar(select(func.clock_timestamp()))
        job.error_code = problem.code if problem else None
        job.error_message = problem.message if problem else None

    def _mark_started(self, lease: Lease) -> None:
        with self._runtime.database.session() as session, session.begin():
            document = session.scalar(
                update(Document)
                .where(Document.id == lease.document_id, Document.status == DocumentStatus.QUEUED)
                .values(status=DocumentStatus.PROCESSING, started_at=func.now())
                .returning(Document)
            )
        if document:
            self._runtime.announce(document)

    @contextmanager
    def _alive(self, lease: Lease) -> Generator[None]:
        """Keep the lease while a step takes long, for example a slow answer from the model."""
        stop = threading.Event()

        def beat() -> None:
            started = time.monotonic()
            while not stop.wait(self._runtime.settings.stalled_after_seconds / 4):
                if time.monotonic() - started > LONGEST_JOB:
                    return
                try:
                    with self._runtime.database.session() as session, session.begin():
                        if not lease.beat(session):
                            return
                except SQLAlchemyError:
                    log.warning("heartbeat_failed", exc_info=True)

        thread = threading.Thread(target=beat, name="heartbeat", daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()

    def recover(self) -> None:
        """Take care of jobs that were lost on the way. Runs on a schedule."""
        with self._runtime.database.session() as session, session.begin():
            stalled = jobs.forgotten(session, self._runtime.settings)
        for lease in stalled:
            log.warning("worker_lost", job=str(lease.job_id), document=str(lease.document_id))
            try:
                self._failed(lease, WORKER_LOST)
            except LeaseLost:
                continue
        try:
            with self._runtime.database.session() as session, session.begin():
                jobs.send_again(session, self._runtime.queue)
        except SQLAlchemyError:
            raise
        except Exception as error:
            log.warning("queue_unreachable", reason=str(error))
            return
        self._runtime.dispatch()

    def clean_up(self) -> None:
        """Remove what is left of deleted documents. Runs once a day."""
        files = clear_storage(self._runtime)
        with self._runtime.database.session() as session, session.begin():
            forgotten = forget_unused(session)
        log.info("cleaned_up", files=files, meanings=forgotten)
