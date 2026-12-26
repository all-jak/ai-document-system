"""The work of each kind of job.

A step may be stopped at any point and run again by another worker, so it skips what is
stored already and writes in small transactions that only succeed while the job is
still its own.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator, Sequence
from itertools import batched
from uuid import UUID

import structlog
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from docintel.db.models import Chunk, Document, DocumentPage, Record, RecordLine
from docintel.db.types import ChunkKind, JobKind
from docintel.pipeline.errors import DocumentError
from docintel.pipeline.reader import Source, open_source
from docintel.processing.jobs import WRITE_EVERY, Lease
from docintel.runtime import Runtime
from docintel.services import checks, pages, texts
from docintel.services.indexing import (
    forget_records,
    invoices_on,
    page_chunks,
    record_chunks,
)
from docintel.services.meanings import IfPossible

log = structlog.get_logger(__name__)

PAGES_PER_WRITE = 100
RECORDS_PER_WRITE = 500
TEXTS_PER_WRITE = 64


# --- Inspect -------------------------------------------------------------------


def inspect(runtime: Runtime, lease: Lease) -> None:
    with runtime.database.session() as session:
        document = lease.document(session)
    with (
        runtime.storage.local(document.storage_key) as path,
        open_source(path, document.kind) as source,
    ):
        page_count = source.page_count
    if page_count > runtime.settings.max_pages:
        raise DocumentError(
            "too_many_pages",
            f"The document has {page_count:,} pages. "
            f"At most {runtime.settings.max_pages:,} are allowed.",
        )
    if page_count == 0:
        raise DocumentError("empty_file", "The document has no pages.")
    with runtime.database.session() as session, session.begin():
        document = lease.hold(session)
        document.page_count = page_count


# --- Read ----------------------------------------------------------------------


def read(runtime: Runtime, lease: Lease) -> None:
    numbers: list[int] = lease.payload["pages"]
    with runtime.database.session() as session:
        document = lease.document(session)
        stored = set(
            session.scalars(
                select(DocumentPage.number).where(
                    DocumentPage.document_id == document.id, DocumentPage.number.in_(numbers)
                )
            )
        )
    with (
        runtime.storage.local(document.storage_key) as path,
        open_source(path, document.kind, runtime.settings.ocr_threads) as source,
    ):
        waiting: list[DocumentPage] = []
        written = time.monotonic()
        for number in numbers:
            if number in stored:
                continue
            waiting.append(_read_page(source, number, document.id))
            if time.monotonic() - written >= WRITE_EVERY or len(waiting) >= PAGES_PER_WRITE:
                _keep_pages(runtime, lease, waiting)
                waiting = []
                written = time.monotonic()
        if waiting:
            _keep_pages(runtime, lease, waiting)


def _read_page(source: Source, number: int, document_id: UUID) -> DocumentPage:
    started = time.perf_counter()
    try:
        page = source.read(number)
        return pages.read_page(page, document_id, round((time.perf_counter() - started) * 1000))
    except DocumentError as error:
        return pages.failed_page(number, document_id, error.code, error.message)
    except MemoryError, OSError:
        raise  # nothing is wrong with the page, so the job is tried again later
    except Exception:
        log.exception("page_failed", page=number)
        return pages.failed_page(
            number, document_id, "unreadable_page", f"Page {number} could not be read."
        )


def _keep_pages(runtime: Runtime, lease: Lease, read_pages: list[DocumentPage]) -> None:
    with runtime.database.session() as session, session.begin():
        document = lease.hold(session)
        session.add_all(read_pages)
        document.pages_done += len(read_pages)
        document.pages_failed += sum(page.error_code is not None for page in read_pages)
        lease.got_on(session)
    runtime.announce(document)


# --- Split and extract ---------------------------------------------------------

# What talks to the AI model takes 90 MB that the workers for other steps don't need.


def split(runtime: Runtime, lease: Lease) -> None:
    from docintel.processing import extracting

    extracting.split(runtime, lease)


def extract(runtime: Runtime, lease: Lease) -> None:
    from docintel.processing import extracting

    extracting.extract(runtime, lease)


# --- Finish --------------------------------------------------------------------


def finish(runtime: Runtime, lease: Lease) -> None:
    with runtime.database.session() as session, session.begin():
        if checks.has_printed_records(session, lease.document_id):
            checks.lock(session)
        document = lease.hold(session)
        checks.check_document(session, document)
        document.finished_at = session.scalar(select(func.clock_timestamp()))
        checks.settle(session, document, finishing=True)


# --- Index ---------------------------------------------------------------------


def index(runtime: Runtime, lease: Lease) -> None:
    if lease.payload.get("records"):
        _index_records(runtime, lease)
    else:
        _index_pages(runtime, lease, lease.payload["pages"])


def _index_pages(runtime: Runtime, lease: Lease, numbers: Sequence[int]) -> None:
    with runtime.database.session() as session, session.begin():
        lease.hold(session)
        session.execute(
            delete(Chunk).where(
                Chunk.document_id == lease.document_id,
                Chunk.kind == ChunkKind.PAGE,
                Chunk.page.in_(numbers),
            )
        )
        invoice_pages = _pages_with_goods(session, lease.document_id, numbers)
    embedder = IfPossible(runtime.embedder)
    for batch in batched(_page_texts(runtime, lease.document_id, numbers), TEXTS_PER_WRITE):
        with runtime.database.session() as session, session.begin():
            chunks = page_chunks(session, embedder, lease.document_id, batch, invoice_pages)
        with runtime.database.session() as session, session.begin():
            lease.hold(session)
            # Only now, because somebody may have added an invoice in the meantime.
            invoices = invoices_on(session, lease.document_id, min(numbers), max(numbers))
            for chunk in chunks:
                chunk.record_id = invoices.get(chunk.page)
            session.add_all(chunks)
    if embedder.problem:  # so that the job is tried again
        raise embedder.problem


def _pages_with_goods(session: Session, document_id: UUID, numbers: Sequence[int]) -> set[int]:
    """Those of the pages that belong to an invoice of which it is known what was bought."""
    spans = session.execute(
        select(Record.first_page, Record.last_page).where(
            Record.document_id == document_id,
            Record.first_page <= max(numbers),
            Record.last_page >= min(numbers),
            Record.lines.any(RecordLine.description.is_not(None)),
        )
    )
    return {page for first, last in spans for page in range(first, last + 1)}


def _page_texts(
    runtime: Runtime, document_id: UUID, numbers: Sequence[int]
) -> Iterator[tuple[int, str]]:
    with runtime.database.session() as session:
        stored = session.execute(
            select(DocumentPage.number, DocumentPage.text)
            .where(DocumentPage.document_id == document_id, DocumentPage.number.in_(numbers))
            .order_by(DocumentPage.number)
        ).all()
    for number, text in stored:
        for piece in texts.split(text):
            yield number, piece


def _index_records(runtime: Runtime, lease: Lease) -> None:
    with runtime.database.session() as session:
        ids = session.scalars(
            select(Record.id)
            .where(Record.document_id == lease.document_id)
            .order_by(Record.position)
        ).all()
    embedder = IfPossible(runtime.embedder)
    for batch in batched(ids, RECORDS_PER_WRITE):
        with runtime.database.session() as session, session.begin():
            records = session.scalars(
                select(Record).where(Record.id.in_(batch)).options(selectinload(Record.lines))
            ).all()
            chunks = record_chunks(session, embedder, records)
        with runtime.database.session() as session, session.begin():
            lease.hold(session)
            versions = dict(
                session.execute(select(Record.id, Record.version).where(Record.id.in_(batch))).all()
            )
            indexed = set(
                session.scalars(
                    select(Chunk.record_id).where(
                        Chunk.record_id.in_(batch), Chunk.kind == ChunkKind.RECORD
                    )
                )
            )
            # What was corrected in the meantime has been indexed by the correction. What was
            # only decided on has not, but says the same as before.
            current = {
                record.id
                for record in records
                if versions.get(record.id) == record.version
                or (record.id in versions and record.id not in indexed)
            }
            forget_records(session, current)
            session.add_all(chunk for chunk in chunks if chunk.record_id in current)
    if embedder.problem:
        raise embedder.problem


STEPS: dict[JobKind, Callable[[Runtime, Lease], None]] = {
    JobKind.INSPECT: inspect,
    JobKind.READ: read,
    JobKind.SPLIT: split,
    JobKind.EXTRACT: extract,
    JobKind.FINISH: finish,
    JobKind.INDEX: index,
}


def leave_behind(session: Session, lease: Lease, document: Document, message: str) -> None:
    """Record what a job that has failed for good leaves undone."""
    if lease.kind is not JobKind.READ:
        return
    numbers: list[int] = lease.payload["pages"]
    stored = set(
        session.scalars(
            select(DocumentPage.number).where(
                DocumentPage.document_id == document.id, DocumentPage.number.in_(numbers)
            )
        )
    )
    missing = [number for number in numbers if number not in stored]
    session.add_all(pages.failed_page(n, document.id, "unreadable_page", message) for n in missing)
    document.pages_done += len(missing)
    document.pages_failed += len(missing)
