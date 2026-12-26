"""Checking two sets of documents against each other, such as invoices and a ledger."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import batched
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, exists, func, insert, or_, select
from sqlalchemy import delete as remove
from sqlalchemy.orm import Session, aliased, defer

from docintel.db.models import (
    Document,
    Event,
    Reconciliation,
    ReconciliationPair,
    Record,
    RecordLine,
    ValidationIssue,
)
from docintel.db.types import DocumentStatus, ReviewStatus
from docintel.domain.invoice import DocumentType, LineItem
from docintel.domain.reconcile import (
    COMPARED_FIELDS,
    Entry,
    PairStatus,
    Summary,
    as_credit,
    reconcile,
)
from docintel.domain.validation import plain_amount
from docintel.runtime import Runtime
from docintel.services.checks import DUPLICATES
from docintel.services.errors import Conflict, Invalid, NotFound
from docintel.services.library import Part
from docintel.services.tabular import Cell, csv_lines

type Side = Literal["left", "right"]

MOST_FILES = 5_000
"""Per side, like the next one."""
MOST_ENTRIES = 25_000
"""A comparison of this size takes about ten seconds."""
LONGEST_NAME = 200
LONGEST_FILENAME = 80
ROWS_AT_ONCE = 1000
CHANGING = ("corrected", "added", "rejected", "open")
"""What people do that can change the result. Approving an invoice does not."""


@dataclass(frozen=True, slots=True)
class Pairs:
    pairs: list[ReconciliationPair]
    more: bool


@dataclass(frozen=True, slots=True)
class PairInOrder:
    pair: ReconciliationPair
    number: int
    previous: int | None
    next: int | None


@dataclass(frozen=True, slots=True)
class _Contents:
    """The invoices of some documents, for comparing and as they go into the report."""

    entries: list[Entry]
    shown: dict[str | None, dict[str, Any]]
    documents: list[dict[str, Any]]


def compare(
    runtime: Runtime,
    name: str,
    left: Sequence[UUID],
    right: Sequence[UUID],
    *,
    user_id: UUID | None = None,
) -> UUID:
    """Pair the invoices of both sides, note every difference, and keep the result."""
    for side, ids in (("left", left), ("right", right)):
        if len(ids) > MOST_FILES:
            message = f"Compare at most {MOST_FILES:,} files at once, not {len(ids):,}."
            raise Invalid("too_many_files", message, side)
    if set(left) & set(right):
        raise Invalid("same_document", "A document can't be compared with itself.", "right")
    with runtime.database.session() as session, session.begin():
        ours, theirs = _contents(session, "left", left), _contents(session, "right", right)
        result = reconcile(ours.entries, theirs.entries)
        report = Reconciliation(
            name=" ".join(name.split())[:LONGEST_NAME]
            or f"{_called(ours.documents)} against {_called(theirs.documents)}",
            left_documents=ours.documents,
            right_documents=theirs.documents,
            summary=_summary(result.summary),
            created_by=user_id,
        )
        session.add(report)
        session.flush()
        rows = (
            {
                "reconciliation_id": report.id,
                "position": position,
                "status": pair.status,
                "matched_on": pair.matched_on,
                "left": ours.shown.get(pair.left_id),
                "right": theirs.shown.get(pair.right_id),
                "differences": [entry.model_dump(mode="json") for entry in pair.differences],
                "not_compared": pair.not_compared,
            }
            for position, pair in enumerate(result.pairs, 1)
        )
        for some in batched(rows, ROWS_AT_ONCE):
            session.execute(insert(ReconciliationPair), list(some))
        return report.id


def get(runtime: Runtime, report_id: UUID) -> Reconciliation:
    with runtime.database.session() as session:
        return _report(session, report_id)


def is_outdated(runtime: Runtime, report_id: UUID) -> bool:
    """Whether the invoices may have other values by now than in the report."""
    with runtime.database.session() as session:
        report = _report(session, report_id)
        sides = (report.left_documents, report.right_documents)
        ids = {UUID(one["id"]) for side in sides for one in side}
        alone = {UUID(side[0]["id"]) for side in sides if len(side) == 1}
        there = select(func.count()).select_from(Document).where(Document.id.in_(ids))
        if session.scalar(there) != len(ids):
            return True
        changed = exists().where(
            Event.document_id.in_(ids),
            Event.created_at > report.created_at,
            or_(
                Event.stage.not_in(("review", "index")),
                and_(
                    Event.details["action"].astext.in_(CHANGING),
                    # All copies were set aside or reopened at once. They count as before,
                    # unless the originals are on the same side.
                    or_(Event.document_id.not_in(alone), ~Event.details.has_key("record_ids")),
                ),
            ),
        )
        return bool(session.scalar(select(changed)))


def latest(runtime: Runtime, limit: int = 50, offset: int = 0) -> Part[Reconciliation]:
    """Without the files that were compared, which can be thousands each time."""
    files = (Reconciliation.left_documents, Reconciliation.right_documents)
    newest = (
        select(Reconciliation)
        .options(*(defer(side, raiseload=True) for side in files))
        .order_by(Reconciliation.id.desc())
    )
    with runtime.database.session() as session:
        return Part.of(session.scalars(newest.limit(limit + 1).offset(offset)).all(), limit)


def pairs(
    runtime: Runtime,
    report_id: UUID,
    status: PairStatus | None = None,
    limit: int = 100,
    offset: int = 0,
) -> Pairs:
    with runtime.database.session() as session:
        _report(session, report_id)
        query = _pairs(report_id)
        if status:
            query = query.where(ReconciliationPair.status == status)
        found = session.scalars(query.limit(limit + 1).offset(offset)).all()
    return Pairs(list(found[:limit]), more=len(found) > limit)


def pair(
    runtime: Runtime, report_id: UUID, position: int, status: PairStatus | None = None
) -> PairInOrder:
    """One pair, and which ones stand next to it among those with this status."""
    here = ReconciliationPair.position
    counted = [ReconciliationPair.reconciliation_id == report_id]
    if status:
        counted.append(ReconciliationPair.status == status)
    with runtime.database.session() as session:
        _report(session, report_id)
        found = session.get(ReconciliationPair, (report_id, position))
        if found is None:
            raise NotFound("pair_not_found", "This comparison does not have such a pair.")
        before, previous = session.execute(
            select(func.count(), func.max(here)).where(*counted, here < position)
        ).one()
        following = session.scalar(select(func.min(here)).where(*counted, here > position))
    return PairInOrder(found, before + 1, previous, following)


def delete(runtime: Runtime, report_id: UUID) -> None:
    with runtime.database.session() as session, session.begin():
        _report(session, report_id)
        session.execute(remove(Reconciliation).where(Reconciliation.id == report_id))


def _report(session: Session, report_id: UUID) -> Reconciliation:
    report = session.get(Reconciliation, report_id)
    if report is None:
        raise NotFound("comparison_not_found", "This comparison does not exist any more.")
    return report


def _pairs(report_id: UUID) -> Select[ReconciliationPair]:
    return (
        select(ReconciliationPair)
        .where(ReconciliationPair.reconciliation_id == report_id)
        .order_by(ReconciliationPair.position)
    )


# --- What is compared --------------------------------------------------------


def _contents(session: Session, side: Side, ids: Sequence[UUID]) -> _Contents:
    documents = {
        document.id: document
        for document in session.scalars(select(Document).where(Document.id.in_(ids)))
    }
    for document_id in ids:
        if document_id not in documents:
            raise NotFound("document_not_found", "One of these documents does not exist any more.")
        document = documents[document_id]
        if document.status in (DocumentStatus.QUEUED, DocumentStatus.PROCESSING):
            message = f"{document.filename} is still being processed."
            raise Conflict("still_processing", message)
    counted = (
        Record.document_id.in_(ids),
        or_(Record.review_status != ReviewStatus.REJECTED, _is_copy_from_elsewhere(ids)),
    )
    count = session.scalar(select(func.count()).select_from(Record).where(*counted)) or 0
    if not count:
        raise Invalid("no_invoices", "There is no invoice in these documents to compare.", side)
    if count > MOST_ENTRIES:
        message = (
            f"Compare at most {MOST_ENTRIES:,} invoices at once. These documents have {count:,}."
        )
        raise Invalid("too_many_invoices", message, side)

    lines: dict[UUID, list[LineItem]] = {}
    for line in session.scalars(
        select(RecordLine)
        .join(Record, Record.id == RecordLine.record_id)
        .where(*counted)
        .order_by(RecordLine.record_id, RecordLine.position)
    ):
        lines.setdefault(line.record_id, []).append(
            LineItem(
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                amount=line.amount,
            )
        )
    entries: list[Entry] = []
    shown: dict[str | None, dict[str, Any]] = {}
    invoices = dict.fromkeys(ids, 0)
    for row in session.execute(
        select(
            Record.id,
            Record.document_id,
            Record.first_page,
            Record.sheet,
            Record.row,
            Record.document_type,
            *(getattr(Record, name) for name in COMPARED_FIELDS),
            Record.fields["discount"]["value"].astext.label("discount"),
            Record.fields["shipping"]["value"].astext.label("shipping"),
            Record.fields["total"]["evidence"].astext.is_not(None).label("has_place_for_total"),
        )
        .where(*counted)
        .order_by(Record.document_id, Record.position)
    ):
        invoices[row.document_id] += 1
        # A list may do without totals, but if it has a column for them, none should be missing.
        names_a_total = row.document_type != DocumentType.LEDGER_ENTRY or row.has_place_for_total
        entry = Entry(
            id=str(row.id),
            net=_net(row.subtotal, row.discount, row.shipping),
            lacks_total=row.total is None and names_a_total,
            line_items=tuple(lines.get(row.id, ())),
            **{name: getattr(row, name) for name in COMPARED_FIELDS},
        )
        if row.document_type == DocumentType.CREDIT_NOTE:
            entry = as_credit(entry)
        entries.append(entry)
        shown[str(row.id)] = {
            "record_id": str(row.id),
            "document_id": str(row.document_id),
            "filename": documents[row.document_id].filename,
            "page": row.first_page,
            "sheet": row.sheet,
            "row": row.row,
            **{name: _stored(getattr(entry, name)) for name in COMPARED_FIELDS},
        }
    listed = [
        {"id": str(one), "filename": documents[one].filename, "invoices": count}
        for one, count in invoices.items()
    ]
    return _Contents(entries, shown, listed)


def _is_copy_from_elsewhere(ids: Sequence[UUID]) -> ColumnElement[bool]:
    """Whether an invoice repeats one of a file that isn't on the same side.

    Set aside, it no longer waits to be paid. What the two files say about it is still
    to be compared.
    """
    original = aliased(Record)
    return (
        select(ValidationIssue.id)
        .join(original, original.id == ValidationIssue.related_record_id)
        .where(
            ValidationIssue.record_id == Record.id,
            ValidationIssue.code.in_(DUPLICATES),
            original.document_id.not_in(ids),
        )
        .correlate(Record)
        .exists()
    )


def _called(listed: list[dict[str, Any]]) -> str:
    first = listed[0]["filename"]
    if len(first) > LONGEST_FILENAME:
        first = first[: LONGEST_FILENAME - 1] + "…"
    return f"{first} and {len(listed) - 1:,} more" if len(listed) > 1 else first


def _net(subtotal: Decimal | None, discount: str | None, shipping: str | None) -> Decimal | None:
    if subtotal is None or not (discount or shipping):
        return None
    return subtotal - abs(Decimal(discount or 0)).copy_sign(subtotal) + Decimal(shipping or 0)


def _summary(summary: Summary) -> dict[str, Any]:
    stored = summary.model_dump()
    for side in ("left_total", "right_total"):
        stored[side] = {currency: plain_amount(total) for currency, total in stored[side].items()}
    return stored


def _stored(value: Any) -> str | None:
    if isinstance(value, Decimal):
        return plain_amount(value)
    return None if value is None else str(value)


# --- Export ------------------------------------------------------------------

_RESULTS = {
    PairStatus.MATCHED: "Equal",
    PairStatus.MISMATCHED: "Different",
    PairStatus.LEFT_ONLY: "Only left",
    PairStatus.RIGHT_ONLY: "Only right",
}
_SHOWN = {
    "filename": "file",
    "page": "page",
    "sheet": "sheet",
    "row": "row",
    "invoice_number": "number",
    "invoice_date": "date",
    "supplier_name": "supplier",
    "currency": "currency",
    "subtotal": "subtotal",
    "tax": "tax",
    "total": "total",
}


def export(runtime: Runtime, report_id: UUID) -> Iterator[bytes]:
    """The whole report as a CSV file."""
    get(runtime, report_id)
    columns = [
        "Result",
        "Differences",
        *(f"{side} {label}" for side in ("Left", "Right") for label in _SHOWN.values()),
        "Matched on",
        "Not compared",
    ]
    return csv_lines(columns, _rows(runtime, report_id))


def _rows(runtime: Runtime, report_id: UUID) -> Iterator[list[Cell]]:
    with runtime.database.session() as session:
        in_parts = {"yield_per": ROWS_AT_ONCE}
        for pair in session.scalars(_pairs(report_id), execution_options=in_parts):
            yield [
                _RESULTS[pair.status],
                "; ".join(_in_words(difference) for difference in pair.differences),
                *_cells(pair.left),
                *_cells(pair.right),
                pair.matched_on,
                ", ".join(_label(name) for name in pair.not_compared),
            ]


def _cells(shown: dict[str, Any] | None) -> list[Cell]:
    if shown is None:
        return [None] * len(_SHOWN)
    # Reports from before sheets and rows were known only have the page.
    values = {name: shown.get(name) for name in _SHOWN}
    if values["sheet"] or values["row"]:
        values["page"] = None
    amounts = {
        name: Decimal(value) for name in ("subtotal", "tax", "total") if (value := shown[name])
    }
    return list((values | amounts).values())


def _in_words(difference: dict[str, Any]) -> str:
    left, right = difference["left"] or "nothing", difference["right"] or "nothing"
    text = f"{_label(difference['field'])}: {left} / {right}"
    if delta := difference["delta"]:
        text += f" ({'' if delta.startswith('-') else '+'}{delta})"
    return text


def _label(field: str) -> str:
    """``line_items.2.amount`` is the amount in line 3."""
    parts = field.split(".")
    if parts[0] != "line_items" or len(parts) == 1:
        return field.replace("_", " ")
    if parts[1] == "right":
        return f"line {int(parts[2]) + 1} on the right"
    name = f" {parts[2].replace('_', ' ')}" if len(parts) > 2 else ""
    return f"line {int(parts[1]) + 1}{name}"
