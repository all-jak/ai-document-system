"""Looking up invoices: one of them, those of a document, and the next one to review."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, or_, select, tuple_
from sqlalchemy.orm import Session, defer, selectinload

from docintel.db.models import Correction, Document, Event, Record, User
from docintel.db.types import DocumentStatus, ReviewStatus
from docintel.domain.invoice import DocumentType
from docintel.runtime import Runtime
from docintel.services.errors import NotFound
from docintel.services.library import Part
from docintel.services.records import to_invoice
from docintel.services.search import Filters
from docintel.services.tabular import Cell, csv_lines

ROWS_AT_ONCE = 1000


@dataclass(frozen=True, slots=True)
class Copy:
    """Where the other copy of a duplicate is."""

    record_id: UUID
    document_id: UUID
    filename: str
    page: int
    sheet: str | None
    row: int | None


@dataclass(frozen=True, slots=True)
class Full:
    record: Record
    document: Document
    reviewed_by: str | None
    copies: dict[UUID, Copy]


def of_document(
    runtime: Runtime,
    document_id: UUID,
    *,
    status: ReviewStatus | None = None,
    page_from: int | None = None,
    page_to: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> Part[Record]:
    query = (
        select(Record)
        .where(Record.document_id == document_id)
        .order_by(Record.position)
        .limit(limit + 1)
        .offset(offset)
        .options(defer(Record.fields))
    )
    if status:
        query = query.where(Record.review_status == status)
    if page_from:
        query = query.where(Record.last_page >= page_from)
    if page_to:
        query = query.where(Record.first_page <= page_to)
    with runtime.database.session() as session:
        if session.get(Document, document_id) is None:
            raise NotFound("document_not_found", "This document does not exist.")
        return Part.of(session.scalars(query).all(), limit)


def get(runtime: Runtime, record_id: UUID) -> Full:
    """One invoice with everything a reviewer needs."""
    with runtime.database.session() as session:
        found = session.execute(
            select(Record, Document, User.name)
            .join(Document, Document.id == Record.document_id)
            .outerjoin(User, User.id == Record.reviewed_by)
            .where(Record.id == record_id)
            .options(selectinload(Record.lines), selectinload(Record.issues))
        ).one_or_none()
        if found is None:
            raise _no_record()
        record, document, reviewed_by = found
        related = {issue.related_record_id for issue in record.issues if issue.related_record_id}
        copies = {
            copy.record_id: Copy(**copy._mapping)
            for copy in session.execute(
                select(
                    Record.id.label("record_id"),
                    Record.document_id,
                    Document.filename,
                    Record.first_page.label("page"),
                    Record.sheet,
                    Record.row,
                )
                .join(Document, Document.id == Record.document_id)
                .where(Record.id.in_(related))
            )
        }
        return Full(record, document, reviewed_by, copies)


def _no_record() -> NotFound:
    return NotFound("record_not_found", "This invoice does not exist any more.")


# --- What people did -----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Change:
    field: str
    old: Any
    new: Any


@dataclass(frozen=True, slots=True)
class Step:
    at: datetime
    action: str
    user: str | None
    reason: str | None
    changes: list[Change]


def history(runtime: Runtime, record_id: UUID) -> list[Step]:
    """Corrections and decisions, latest first."""
    with runtime.database.session() as session:
        document_id = session.scalar(select(Record.document_id).where(Record.id == record_id))
        if document_id is None:
            raise _no_record()
        changes: dict[int, list[Change]] = {}
        corrections = select(Correction).where(Correction.record_id == record_id)
        for one in session.scalars(corrections.order_by(Correction.id)):
            change = Change(one.field, one.old_value, one.new_value)
            changes.setdefault(one.record_version, []).append(change)
        steps = session.execute(
            select(Event, User.name)
            .outerjoin(User, User.id == Event.user_id)
            .where(
                Event.document_id == document_id,
                or_(
                    Event.details["record_id"].astext == str(record_id),
                    Event.details["record_ids"].contains([str(record_id)]),
                ),
            )
            .order_by(Event.id.desc())
        )
        return [
            Step(
                event.created_at,
                event.details["action"],
                user,
                event.details.get("reason"),
                changes.get(event.details["version"], [])
                if event.details["action"] == "corrected"
                else [],
            )
            for event, user in steps
        ]


# --- The review queue ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Waiting:
    record_id: UUID | None
    document_id: UUID | None
    count: int


def next_to_review(runtime: Runtime, after: UUID | None = None) -> Waiting:
    """The invoice that has waited longest, or the next one in line after another."""
    with runtime.database.session() as session:
        waiting = _waiting()
        count = session.scalar(select(func.count()).select_from(waiting.subquery())) or 0
        following = _following(session, waiting, after) if after else None
        found = following or session.execute(_first(waiting.where(Record.id != after))).first()
        return Waiting(found.id if found else None, found.document_id if found else None, count)


def _waiting() -> Select:
    return (
        select(Record.id, Record.document_id)
        .join(Document, Document.id == Record.document_id)
        .where(
            Record.review_status == ReviewStatus.NEEDS_REVIEW,
            # Invoices of a document that is still being processed can't be corrected yet.
            Document.status == DocumentStatus.NEEDS_REVIEW,
        )
    )


def _first(waiting: Select) -> Select:
    return waiting.order_by(Record.document_id, Record.position).limit(1)


def _following(session: Session, waiting: Select, after: UUID) -> Any:
    place = session.execute(
        select(Record.document_id, Record.position).where(Record.id == after)
    ).one_or_none()
    if place is None:
        return None
    later = tuple_(Record.document_id, Record.position) > tuple_(*place)
    return session.execute(_first(waiting.where(later))).first()


# --- Export ----------------------------------------------------------------------

_COLUMNS = (
    "File",
    "Page",
    "Sheet",
    "Row",
    "Type",
    "Invoice number",
    "Invoice date",
    "Supplier",
    "Customer",
    "Currency",
    "Subtotal",
    "Discount",
    "Shipping",
    "Tax",
    "Total",
    "Status",
)
_TYPES = {
    DocumentType.INVOICE: "Invoice",
    DocumentType.CREDIT_NOTE: "Credit note",
    DocumentType.RECEIPT: "Receipt",
    DocumentType.LEDGER_ENTRY: "Ledger entry",
}
_STATUSES = {
    ReviewStatus.NEEDS_REVIEW: "Needs review",
    ReviewStatus.PASSED: "Checked automatically",
    ReviewStatus.APPROVED: "Approved",
    ReviewStatus.REJECTED: "Set aside",
}


def export(runtime: Runtime, filters: Filters) -> Iterator[bytes]:
    """Every invoice that passes the filters as a CSV file, newest upload first."""
    return csv_lines(_COLUMNS, _rows(runtime, filters))


def _rows(runtime: Runtime, filters: Filters) -> Iterator[list[Cell]]:
    query = (
        select(Record, Document.filename)
        .join(Document, Document.id == Record.document_id)
        .where(*filters.conditions())
        .order_by(Record.document_id.desc(), Record.position)
        .execution_options(yield_per=ROWS_AT_ONCE)
    )
    with runtime.database.session() as session:
        for record, filename in session.execute(query):
            invoice = to_invoice(record, with_lines=False)
            yield [
                filename,
                None if record.sheet or record.row else record.first_page,
                record.sheet,
                record.row,
                _TYPES[record.document_type],
                record.invoice_number,
                record.invoice_date,
                record.supplier_name,
                record.customer_name,
                record.currency,
                record.subtotal,
                invoice.discount.value,
                invoice.shipping.value,
                record.tax,
                record.total,
                _STATUSES[record.review_status],
            ]
