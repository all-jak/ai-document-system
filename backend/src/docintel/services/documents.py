"""Uploading documents, processing them again, and deleting them."""

from __future__ import annotations

import unicodedata
from contextlib import suppress
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import BinaryIO, Literal
from uuid import UUID

import structlog
from sqlalchemy import and_, func, select
from sqlalchemy import delete as remove
from sqlalchemy.orm import Session

from docintel.db.models import Chunk, DeletedFile, Document, DocumentPage, Job, Record
from docintel.db.types import DocumentStatus, JobStatus
from docintel.pipeline.files import identify
from docintel.processing import jobs, planning
from docintel.runtime import Runtime
from docintel.services import checks, reviews
from docintel.services.errors import Conflict, NotFound
from docintel.services.history import count, note
from docintel.services.records import worked_on
from docintel.storage import receive

log = structlog.get_logger(__name__)

LONGEST_NAME = 200
RETRIED_AT_ONCE = 200
"""So many documents are started again by one request, which takes a few seconds."""
UNFINISHED = (DocumentStatus.QUEUED, DocumentStatus.PROCESSING)


@dataclass(frozen=True)
class Upload:
    document_id: UUID
    duplicate: bool
    """The same file was uploaded before, so nothing new was created."""


def accept(
    runtime: Runtime,
    filename: str,
    stream: BinaryIO,
    *,
    user_id: UUID | None = None,
    force: bool = False,
) -> Upload:
    """Store a file and start processing it. ``force`` accepts a second copy of a file."""
    name = clean_name(filename)
    with receive(stream, runtime.settings.max_upload_mb * 1024 * 1024) as incoming:
        file_type = identify(name, incoming.head)
        extension = PurePosixPath(name).suffix.lower()
        key: str | None = None
        try:
            with runtime.database.session() as session, session.begin():
                # Two uploads of the same file at the same moment wait for each other here.
                lock = func.pg_advisory_xact_lock(func.hashtextextended(incoming.sha256, 0))
                session.execute(select(lock))
                same_file = select(Document).where(Document.sha256 == incoming.sha256)
                existing = session.scalar(same_file.order_by(Document.id).limit(1))
                if existing and not force:
                    return Upload(existing.id, duplicate=True)
                key = runtime.storage.keep(incoming, extension)
                document = Document(
                    filename=name,
                    kind=file_type.kind,
                    media_type=file_type.media_type,
                    size_bytes=incoming.size,
                    sha256=incoming.sha256,
                    storage_key=key,
                    uploaded_by=user_id,
                )
                session.add(document)
                session.flush()
                note(session, document, "upload", "Uploaded", user_id=user_id)
                planning.advance(session, document, runtime.settings)
        except BaseException:
            if key:
                runtime.storage.delete(key)
            raise
    runtime.announce(document)
    runtime.dispatch(document.id)
    return Upload(document.id, duplicate=False)


def reprocess(
    runtime: Runtime,
    document_id: UUID,
    scope: Literal["failed", "all"],
    *,
    user_id: UUID | None = None,
    discard_reviews: bool = False,
) -> None:
    """Process a document again: only what did not work, or everything from the start."""
    with runtime.database.session() as session, session.begin():
        checks.lock(session)
        document = _locked(session, document_id)
        if document.status in UNFINISHED:
            raise Conflict("still_processing", "This document is still being processed.")
        if scope == "all":
            _forget_everything(session, document, discard_reviews)
            message = "Started over"
        else:
            _forget_failures(session, document)
            message = "Trying the failed parts again"
        jobs.cancel(session, document.id)
        document.run += 1
        document.status = DocumentStatus.QUEUED
        document.error_code = document.error_message = None
        document.started_at = document.finished_at = None
        note(session, document, "upload", message, user_id=user_id)
        planning.advance(session, document, runtime.settings)
        checks.recheck_orphans(session)
    runtime.announce(document)
    runtime.dispatch(document.id)


def retry(runtime: Runtime, job_id: UUID, *, user_id: UUID | None = None) -> UUID:
    """Try a failed step again, together with what else has failed in the document."""
    with runtime.database.session() as session:
        job = session.get(Job, job_id)
    if job is None:
        raise NotFound("job_not_found", "This job does not exist any more.")
    if job.status is not JobStatus.FAILED:
        raise Conflict("not_failed", "Only a job that has failed can be tried again.")
    reprocess(runtime, job.document_id, "failed", user_id=user_id)
    return job.document_id


def retry_all(runtime: Runtime, *, user_id: UUID | None = None) -> tuple[int, int]:
    """Try again whatever has failed, for example after a service was down.

    The oldest goes first. Returns how many documents were started again, and how many
    are left for the next time.
    """
    with runtime.database.session() as session:
        failed = session.scalars(
            select(Job.document_id)
            .join(Document, and_(Document.id == Job.document_id, Document.run == Job.run))
            .where(Job.status == JobStatus.FAILED, Document.status.not_in(UNFINISHED))
            .group_by(Job.document_id)
            .order_by(func.min(Job.created_at))
        ).all()
    started = 0
    for document_id in failed[:RETRIED_AT_ONCE]:
        # Somebody else may have been faster with one of them.
        with suppress(Conflict, NotFound):
            reprocess(runtime, document_id, "failed", user_id=user_id)
            started += 1
    return started, max(0, len(failed) - RETRIED_AT_ONCE)


def _locked(session: Session, document_id: UUID) -> Document:
    document = session.get(Document, document_id, with_for_update=True)
    if document is None:
        raise NotFound("document_not_found", "This document does not exist.")
    return document


def _forget_failures(session: Session, document: Document) -> None:
    failed = session.scalars(
        remove(DocumentPage)
        .where(DocumentPage.document_id == document.id, DocumentPage.error_code.is_not(None))
        .returning(DocumentPage.number)
    ).all()
    document.pages_done -= len(failed)
    document.pages_failed = 0
    if failed and document.kind in planning.WORKBOOKS:
        # Nobody knows yet what is on them. Invoices that go over several of them are put
        # together again.
        document.invoices_expected = None
        printed = and_(Record.document_id == document.id, Record.row.is_(None), ~worked_on())
        session.execute(remove(Record).where(printed))


def _forget_everything(session: Session, document: Document, discard_reviews: bool) -> None:
    reviewed = session.scalar(
        select(func.count())
        .select_from(Record)
        .where(Record.document_id == document.id, worked_on())
    )
    if reviewed and not discard_reviews:
        raise Conflict(
            "reviewed_records",
            f"{count(reviewed, 'invoice')} in this document {'was' if reviewed == 1 else 'were'} "
            "already worked on by somebody. Starting over discards that work.",
        )
    for table in (Chunk, Record, DocumentPage):
        session.execute(remove(table).where(table.document_id == document.id))
    document.page_count = document.invoices_expected = document.indexed_at = None
    document.pages_done = document.pages_failed = document.invoices_done = 0


def delete(runtime: Runtime, document_id: UUID) -> None:
    """Remove a document with everything that was read from it."""
    with runtime.database.session() as session, session.begin():
        checks.lock(session)
        document = _locked(session, document_id)
        copies = reviews.set_aside_beside(session, document_id)
        session.add(DeletedFile(storage_key=document.storage_key))
        session.delete(document)
        session.flush()
        if copies:
            reviews.count_again(session, copies, document.filename)
        checks.recheck_orphans(session)
    runtime.live.publish({"id": str(document_id), "status": "deleted"})
    _clear(runtime, document.storage_key)


def clear_storage(runtime: Runtime) -> int:
    """Remove the files of deleted documents that are still there, and say how many."""
    with runtime.database.session() as session:
        keys = session.scalars(select(DeletedFile.storage_key)).all()
    return sum(_clear(runtime, key) for key in keys)


def _clear(runtime: Runtime, key: str) -> bool:
    try:
        runtime.storage.delete(key)
    except Exception as error:
        # It stays on the list, and the next clean-up tries again.
        log.warning("file_not_removed", key=key, reason=str(error))
        return False
    with runtime.database.session() as session, session.begin():
        session.execute(remove(DeletedFile).where(DeletedFile.storage_key == key))
    return True


def clean_name(filename: str) -> str:
    """The last part of a file name, without anything that could confuse a reader."""
    name = PurePosixPath(filename.replace("\\", "/")).name
    name = "".join(
        letter for letter in name if unicodedata.category(letter) not in ("Cc", "Cf", "Cs")
    ).strip()
    if len(name) > LONGEST_NAME:
        suffix = PurePosixPath(name).suffix[:10]
        name = name[: LONGEST_NAME - len(suffix)] + suffix
    return name or "document"
