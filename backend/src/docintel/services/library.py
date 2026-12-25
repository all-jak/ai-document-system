"""Looking up documents, their pages, and what happened to them."""

from __future__ import annotations

from collections.abc import Collection, Iterator
from dataclasses import dataclass, field, replace
from itertools import chain
from uuid import UUID

import cv2
from sqlalchemy import Select, and_, func, select, tuple_
from sqlalchemy.orm import Session, defer

from docintel.db.models import Document, DocumentPage, Event, Job, Record, User, ValidationIssue
from docintel.db.types import DocumentStatus, JobStatus, ReviewStatus
from docintel.pipeline.files import FileKind
from docintel.pipeline.image import straighten
from docintel.pipeline.reader import open_source
from docintel.processing.planning import WORKBOOKS
from docintel.runtime import Runtime
from docintel.services.checks import COPIES
from docintel.services.errors import NotFound

LONGEST_HISTORY = 500
JPEG = [cv2.IMWRITE_JPEG_QUALITY, 82, cv2.IMWRITE_JPEG_PROGRESSIVE, 1]


@dataclass(frozen=True, slots=True)
class Part[T]:
    """Some entries of a longer list."""

    items: list[T]
    more: bool

    @classmethod
    def of(cls, found: Collection[T], limit: int) -> Part[T]:
        """``found`` has one entry more than was asked for if there are more."""
        return cls(list(found)[:limit], more=len(found) > limit)


@dataclass(frozen=True, slots=True)
class Copies:
    """The invoices of a document that an earlier one has as well."""

    waiting: int = 0
    set_aside: int = 0
    document_id: UUID | None = None
    """The document that has the originals, if it is only one."""
    filename: str | None = None


@dataclass(frozen=True, slots=True)
class Listed:
    """A document with what a list shows about its contents."""

    document: Document
    uploaded_by: str | None
    records: int
    waiting: int
    """How many of its invoices need a person. None does before the document is finished."""
    first_record: Record | None
    issues: list[ValidationIssue] = field(default_factory=list)
    copies: Copies = Copies()


def documents(
    runtime: Runtime,
    *,
    statuses: Collection[DocumentStatus] = (),
    filename: str | None = None,
    before: UUID | None = None,
    limit: int = 50,
) -> Part[Listed]:
    """The newest documents, or those uploaded before a certain one."""
    query = _listed().order_by(Document.id.desc()).limit(limit + 1)
    if statuses:
        query = query.where(Document.status.in_(statuses))
    if filename:
        query = query.where(Document.filename.icontains(filename, autoescape=True))
    if before:
        query = query.where(Document.id < before)
    with runtime.database.session() as session:
        return Part.of(_load(session, query), limit)


def document(runtime: Runtime, document_id: UUID) -> Listed:
    """One document, with the problems that concern it as a whole."""
    with runtime.database.session() as session:
        found = _load(session, _listed().where(Document.id == document_id))
        if not found:
            raise _no_document()
        of_document = ValidationIssue.document_id == document_id
        issues = select(ValidationIssue).where(of_document, ValidationIssue.record_id.is_(None))
        return replace(
            found[0],
            issues=list(session.scalars(issues.order_by(ValidationIssue.id))),
            copies=_copies(session, document_id),
        )


def _copies(session: Session, document_id: UUID) -> Copies:
    number = dict.fromkeys((ReviewStatus.NEEDS_REVIEW, ReviewStatus.REJECTED), 0)
    originals: set[tuple[UUID, str]] = set()
    for status, found_in, filename, count in session.execute(
        select(Record.review_status, Document.id, Document.filename, func.count())
        .select_from(COPIES)
        .join(Record, Record.id == COPIES.c.record_id)
        .join(Document, Document.id == COPIES.c.found_in)
        .where(COPIES.c.document_id == document_id, Record.review_status.in_(number))
        .group_by(Record.review_status, Document.id)
    ):
        number[status] += count
        originals.add((found_in, filename))
    only = originals.pop() if len(originals) == 1 else (None, None)
    return Copies(*number.values(), *only)


def _listed() -> Select:
    count = select(func.count()).select_from(Record).where(Record.document_id == Document.id)
    waiting = count.where(
        Record.review_status == ReviewStatus.NEEDS_REVIEW,
        Document.status == DocumentStatus.NEEDS_REVIEW,
    )
    first = (
        select(Record.id)
        .where(Record.document_id == Document.id)
        .order_by(Record.position)
        .limit(1)
    )
    return select(
        Document,
        User.name,
        *(part.correlate(Document).scalar_subquery() for part in (count, waiting, first)),
    ).outerjoin(User, User.id == Document.uploaded_by)


def _load(session: Session, query: Select) -> list[Listed]:
    rows = session.execute(query).all()
    ids = [first for *_, first in rows if first]
    firsts = select(Record).where(Record.id.in_(ids)).options(defer(Record.fields))
    records = {record.id: record for record in session.scalars(firsts)} if ids else {}
    return [
        Listed(found, uploaded_by, count, waiting, records.get(first))
        for found, uploaded_by, count, waiting, first in rows
    ]


def _no_document() -> NotFound:
    return NotFound("document_not_found", "This document does not exist.")


def _find(session: Session, document_id: UUID) -> Document:
    found = session.get(Document, document_id)
    if found is None:
        raise _no_document()
    return found


# --- Pages -------------------------------------------------------------------


def pages(runtime: Runtime, document_id: UUID) -> list[DocumentPage]:
    """Every page that was read, without its content."""
    large = (
        DocumentPage.content,
        DocumentPage.sheet_plan,
        DocumentPage.invoice_part,
        DocumentPage.text,
    )
    with runtime.database.session() as session:
        _find(session, document_id)
        query = (
            select(DocumentPage)
            .where(DocumentPage.document_id == document_id)
            .order_by(DocumentPage.number)
            .options(*(defer(column) for column in large))
        )
        return list(session.scalars(query))


def page(runtime: Runtime, document_id: UUID, number: int) -> DocumentPage:
    with runtime.database.session() as session:
        _find(session, document_id)
        found = session.get(DocumentPage, (document_id, number))
        if found is None:
            raise NotFound("page_not_found", "There is no such page, or it was not read yet.")
        return found


@dataclass(frozen=True, slots=True)
class PageImage:
    """How to draw a page. The tag says whether a browser already has the same drawing."""

    document: Document
    number: int
    width: int
    turn: int = 0
    skew: float = 0.0
    ratio: float = 1.42
    """Height to width. The default is that of A4 paper."""

    @property
    def tag(self) -> str:
        look = f"{self.width}-{self.turn}-{self.skew:g}"
        return f"{self.document.sha256[:16]}-{self.number}-{look}"

    def draw(self, runtime: Runtime) -> bytes:
        """A JPEG of the page, upright and straight as it was when it was read."""
        longest = round(self.width * max(self.ratio, 1))
        with (
            runtime.storage.local(self.document.storage_key) as path,
            open_source(path, self.document.kind) as source,
        ):
            try:
                image = source.image(self.number, longest)
            except IndexError:
                raise NotFound("page_not_found", "There is no such page.") from None
        return cv2.imencode(".jpg", straighten(image, self.turn, self.skew), JPEG)[1].tobytes()


def page_image(runtime: Runtime, document_id: UUID, number: int, width: int) -> PageImage:
    with runtime.database.session() as session:
        found = _find(session, document_id)
        if found.kind in WORKBOOKS:
            raise NotFound("no_image", "Sheets have no image. Ask for the page itself.")
        read = session.execute(
            select(
                DocumentPage.turn, DocumentPage.skew, DocumentPage.width, DocumentPage.height
            ).where(DocumentPage.document_id == document_id, DocumentPage.number == number)
        ).one_or_none()
    if read is None or not read.width or not read.height:
        return PageImage(found, number, width)
    return PageImage(found, number, width, read.turn, read.skew, read.height / read.width)


def original(runtime: Runtime, document_id: UUID) -> tuple[Document, Iterator[bytes]]:
    """The file as it was uploaded."""
    with runtime.database.session() as session:
        found = _find(session, document_id)
    content = runtime.storage.read(found.storage_key)
    # Reading the first part now shows whether the file is still there.
    return found, chain([next(content, b"")], content)


# --- History and jobs ----------------------------------------------------------


def events(runtime: Runtime, document_id: UUID) -> list[tuple[Event, str | None]]:
    """What happened to a document and who did it, oldest first."""
    with runtime.database.session() as session:
        _find(session, document_id)
        query = (
            select(Event, User.name)
            .outerjoin(User, User.id == Event.user_id)
            .where(Event.document_id == document_id)
            .order_by(Event.id.desc())
            .limit(LONGEST_HISTORY)
        )
        return [(event, name) for event, name in reversed(session.execute(query).all())]


@dataclass(frozen=True, slots=True)
class Step:
    """A job, and what it is about."""

    job: Job
    filename: str
    document_kind: FileKind

    @property
    def pages(self) -> tuple[int, int] | None:
        """The first and the last page. A workbook has none, and some jobs are about all."""
        if self.document_kind in WORKBOOKS:
            return None
        payload = self.job.payload
        questions = (pages for _, pages in payload.get("questions", ()))
        parts = (payload.get("pages", ()), *questions, *payload.get("groups", ()))
        numbers = [*chain.from_iterable(parts)]
        return (min(numbers), max(numbers)) if numbers else None


def jobs(
    runtime: Runtime,
    *,
    status: JobStatus | None = None,
    after: UUID | None = None,
    limit: int = 50,
) -> Part[Step]:
    """The steps of processing, newest first. Those of earlier runs don't count.

    Waiting ones come in the order in which they will be done.
    """
    current = and_(Document.id == Job.document_id, Document.run == Job.run)
    query = select(Job, Document.filename, Document.kind).join(Document, current).limit(limit + 1)
    if status:
        query = query.where(Job.status == status)
    if status is JobStatus.QUEUED:
        query = query.order_by(Job.priority, Job.id)
        if after:
            known = select(Job.priority, Job.id).where(Job.id == after).scalar_subquery()
            query = query.where(tuple_(Job.priority, Job.id) > known)
    else:
        query = query.order_by(Job.id.desc())
        if after:
            query = query.where(Job.id < after)
    with runtime.database.session() as session:
        return Part.of([Step(*row) for row in session.execute(query)], limit)
