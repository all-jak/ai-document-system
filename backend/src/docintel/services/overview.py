"""How much there is, how much waits, and how the last day went."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from docintel.db.models import Document, Job, Record
from docintel.db.types import DocumentStatus, JobKind, JobStatus, ReviewStatus
from docintel.processing.planning import WORKBOOKS

_WAITING = (JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.FAILED)


@dataclass(frozen=True, slots=True)
class LastDay:
    documents: int
    failed: int
    pages: int
    """Printed ones that were read. Workbooks are kept in blocks, which nobody calls a page."""
    median_seconds: float | None
    """From the start of processing to its end. A later run may do no more than one page."""


@dataclass(frozen=True, slots=True)
class Steps:
    """How many jobs there are of each kind that matters, without those of earlier runs."""

    running: int
    waiting: int
    failed: int
    files_with_failures: int
    longest_wait: float


def documents(session: Session) -> dict[DocumentStatus, int]:
    counts = select(Document.status, func.count()).group_by(Document.status)
    found = dict(tuple(row) for row in session.execute(counts))
    return {status: found.get(status, 0) for status in DocumentStatus}


def records(session: Session) -> dict[ReviewStatus, int]:
    """Invoices of documents that have been processed."""
    unfinished = select(Document.id).where(
        Document.status.in_((DocumentStatus.QUEUED, DocumentStatus.PROCESSING))
    )
    counts = (
        select(Record.review_status, func.count())
        .where(Record.document_id.not_in(unfinished))
        .group_by(Record.review_status)
    )
    found = dict(tuple(row) for row in session.execute(counts))
    return {status: found.get(status, 0) for status in ReviewStatus}


def last_day(session: Session) -> LastDay:
    took = func.extract("epoch", Document.finished_at - Document.started_at)
    read = func.sum(Document.pages_done - Document.pages_failed)
    count, failed, pages, median = session.execute(
        select(
            func.count(),
            func.count().filter(Document.status == DocumentStatus.FAILED),
            func.coalesce(read.filter(Document.kind.not_in(WORKBOOKS)), 0),
            func.percentile_cont(0.5).within_group(took).filter(Document.run == 1),
        ).where(Document.finished_at > func.now() - timedelta(days=1))
    ).one()
    return LastDay(count, failed, pages, None if median is None else float(median))


def jobs(session: Session) -> dict[tuple[JobKind, JobStatus], int]:
    """Steps that wait, run or have failed, without those of earlier runs."""
    current = and_(Document.id == Job.document_id, Document.run == Job.run)
    counts = (
        select(Job.kind, Job.status, func.count())
        .join(Document, current)
        .where(Job.status.in_(_WAITING))
        .group_by(Job.kind, Job.status)
    )
    found = {(kind, status): count for kind, status, count in session.execute(counts)}
    return {(kind, status): found.get((kind, status), 0) for kind in JobKind for status in _WAITING}


def steps(session: Session) -> Steps:
    current = and_(Document.id == Job.document_id, Document.run == Job.run)
    running, waiting, failed, files = session.execute(
        select(
            func.count().filter(Job.status == JobStatus.RUNNING),
            func.count().filter(Job.status == JobStatus.QUEUED),
            func.count().filter(Job.status == JobStatus.FAILED),
            func.count(Job.document_id.distinct()).filter(Job.status == JobStatus.FAILED),
        )
        .join(Document, current)
        .where(Job.status.in_(_WAITING))
    ).one()
    return Steps(running, waiting, failed, files, longest_wait(session))


def longest_wait(session: Session) -> float:
    """Seconds since the first of the waiting jobs could have been started."""
    first = select(func.min(Job.available_at)).where(
        Job.status == JobStatus.QUEUED, Job.available_at <= func.now()
    )
    waited = func.extract("epoch", func.now() - first.scalar_subquery())
    return float(session.scalar(select(waited)) or 0)
