"""What people do with extracted invoices: correct, approve, set aside, type in."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from itertools import groupby
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from docintel.db.models import (
    Correction,
    Document,
    DocumentPage,
    Record,
    ValidationIssue,
)
from docintel.db.types import DocumentStatus, ReviewStatus
from docintel.domain.amounts import TOO_LARGE, is_rate
from docintel.domain.currency import CURRENCY_CODES
from docintel.domain.invoice import (
    AMOUNT_FIELDS,
    LINE_COLUMNS,
    LINE_RATES,
    SCALAR_FIELDS,
    DocumentType,
    FieldStatus,
    Invoice,
    LineItem,
)
from docintel.domain.validation import LABELS
from docintel.processing.planning import WORKBOOKS
from docintel.runtime import Runtime
from docintel.services import checks
from docintel.services.checks import COPIES
from docintel.services.errors import Conflict, Invalid, NotFound
from docintel.services.history import count, note
from docintel.services.indexing import claim_pages, forget_records, record_chunks
from docintel.services.meanings import IfPossible
from docintel.services.records import (
    AFTER_ALL,
    new_record,
    place,
    to_invoice,
    write,
)

type Decision = Literal["approved", "rejected", "open"]
type AboutCopies = Literal["rejected", "open"]

LONGEST_TEXT = 500
MOST_LINES = 1000


class Line(BaseModel):
    """A line item as a person enters it.

    What is not sent of a line that was there before stays as it is, and so does any
    doubt about it.
    """

    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    quantity: Decimal | str | None = None
    unit_price: Decimal | str | None = None
    discount_rate: Decimal | str | None = None
    discount: Decimal | str | None = None
    tax_rate: Decimal | str | None = None
    tax: Decimal | str | None = None
    amount: Decimal | str | None = None
    was: int | None = None
    """Which of the present lines this is, counted from 0. A new line has none."""


def correct(
    runtime: Runtime,
    record_id: UUID,
    version: int,
    changes: Mapping[str, Any],
    *,
    user_id: UUID | None = None,
) -> None:
    """Change values and check the invoice again. Sending the same value confirms it."""
    with runtime.database.session() as session, session.begin():
        checks.lock(session)
        document, record = _open(session, record_id, version)
        if not changes:
            return
        invoice = to_invoice(record)
        for name, value in changes.items():
            old, new = _apply(invoice, name, value)
            session.add(
                Correction(
                    record_id=record.id,
                    user_id=user_id,
                    field=name,
                    old_value=old,
                    new_value=new,
                    record_version=version,
                )
            )
        write(record, invoice)
        _reopen(record)
        session.flush()
        _check_again(session, document, [record])
        _index_again(runtime, session, record)
        fields = ", ".join(LABELS.get(name, name.replace("_", " ")) for name in changes)
        message = f"Corrected {_name(record)}: {fields}"
        _remember(session, document, record, "corrected", version, message, user_id)
    runtime.announce(document)


def _index_again(runtime: Runtime, session: Session, record: Record) -> None:
    """Let the search know."""
    forget_records(session, [record.id])
    session.add_all(record_chunks(session, IfPossible(runtime.embedder), [record]))


def decide(
    runtime: Runtime,
    record_id: UUID,
    version: int,
    decision: Decision,
    *,
    user_id: UUID | None = None,
) -> None:
    """Approve an invoice as it is, set it aside, or take such a decision back."""
    with runtime.database.session() as session, session.begin():
        checks.lock(session)
        document, record = _open(session, record_id, version)
        if decision == "open":
            _reopen(record)
        else:
            now = session.scalar(select(func.now()))
            _decide(record, ReviewStatus(decision), user_id, now)
        session.flush()
        _check_again(session, document, [record])
        verb = {"approved": "Approved", "rejected": "Set aside", "open": "Reopened"}[decision]
        message = f"{verb} {_name(record)}"
        _remember(session, document, record, decision, version, message, user_id)
    runtime.announce(document)


def decide_copies(
    runtime: Runtime, document_id: UUID, decision: AboutCopies, *, user_id: UUID | None = None
) -> int:
    """Set aside every invoice of a file that an earlier file has as well, or take that back.

    Return how many there were. Those that somebody has approved stay approved.
    """
    present = ReviewStatus.NEEDS_REVIEW if decision == "rejected" else ReviewStatus.REJECTED
    with runtime.database.session() as session, session.begin():
        checks.lock(session)
        document = session.get(Document, document_id, with_for_update=True)
        if document is None:
            raise NotFound("document_not_found", "This document does not exist.")
        _refuse_unfinished(document)
        records = session.scalars(
            select(Record)
            .join(COPIES, COPIES.c.record_id == Record.id)
            .where(COPIES.c.document_id == document_id, Record.review_status == present)
            .order_by(Record.position)
            .with_for_update(of=Record)
        ).all()
        if not records:
            return 0
        now = session.scalar(select(func.now()))
        for record in records:
            if decision == "open":
                _reopen(record)
            else:
                _decide(record, ReviewStatus.REJECTED, user_id, now)
        session.flush()
        _check_again(session, document, records)
        verb = "Reopened" if decision == "open" else "Set aside"
        note(
            session,
            document,
            "review",
            f"{verb} {count(len(records), 'invoice')} that "
            f"{'is' if len(records) == 1 else 'are'} in other files as well",
            user_id=user_id,
            record_ids=[str(record.id) for record in records],
            action=decision,
        )
    runtime.announce(document)
    return len(records)


def set_aside_beside(session: Session, document_id: UUID) -> list[UUID]:
    """Invoices in later files that were set aside while this document has the same ones."""
    copies = (
        select(Record.id)
        .join(COPIES, COPIES.c.record_id == Record.id)
        .where(COPIES.c.found_in == document_id, Record.review_status == ReviewStatus.REJECTED)
    )
    return list(session.scalars(copies))


def count_again(session: Session, record_ids: Collection[UUID], deleted: str) -> None:
    """Reopen copies because the file with the originals was deleted, or nobody would have
    these invoices any more. If several files have a copy, the first of them is enough."""
    records = session.scalars(
        select(Record)
        .where(Record.id.in_(record_ids))
        .order_by(Record.document_id, Record.position)
    ).all()
    decisions = {record.id: (record.reviewed_by, record.reviewed_at) for record in records}
    for record in records:
        _reopen(record)
    session.flush()
    checks.check(session, record_ids)
    still_copies = set(
        session.scalars(select(COPIES.c.record_id).where(COPIES.c.record_id.in_(record_ids)))
    )
    for record in records:
        if record.id in still_copies:
            _decide(record, ReviewStatus.REJECTED, *decisions[record.id])
    session.flush()
    reopened = [record for record in records if record.id not in still_copies]
    for document_id, some in groupby(reopened, key=lambda record: record.document_id):
        ids = [record.id for record in some]
        document = session.get_one(Document, document_id)
        checks.settle(session, document)
        reason = f"{deleted} was deleted"
        message = f"Reopened {count(len(ids), 'invoice')}, because {reason}"
        about = list(map(str, ids))
        note(session, document, "review", message, record_ids=about, action="open", reason=reason)


def dismiss(
    runtime: Runtime, document_id: UUID, issue_id: UUID, *, user_id: UUID | None = None
) -> None:
    """Accept a problem with the whole document, for example a page nobody can read."""
    with runtime.database.session() as session, session.begin():
        document = session.get(Document, document_id, with_for_update=True)
        issue = session.get(ValidationIssue, issue_id)
        if document is None or issue is None or issue.document_id != document_id:
            raise NotFound("issue_not_found", "This problem is not listed any more.")
        if issue.record_id is not None:
            raise Invalid("not_dismissible", "Correct or approve the invoice instead.")
        issue.dismissed_at = session.scalar(select(func.now()))
        issue.dismissed_by = user_id
        checks.settle(session, document)
        note(session, document, "review", f"Accepted: {issue.message}", user_id=user_id)
    runtime.announce(document)


def add_by_hand(
    runtime: Runtime,
    document_id: UUID,
    *,
    first_page: int,
    last_page: int | None = None,
    user_id: UUID | None = None,
) -> UUID:
    """Create an empty invoice for a person to fill in."""
    last_page = last_page or first_page
    with runtime.database.session() as session, session.begin():
        checks.lock(session)
        document = session.get(Document, document_id, with_for_update=True)
        if document is None:
            raise NotFound("document_not_found", "This document does not exist.")
        _refuse_unfinished(document)
        if not 1 <= first_page <= last_page <= (document.page_count or 0):
            raise Invalid("no_such_page", "The document does not have these pages.", "first_page")
        page = session.get(DocumentPage, (document.id, first_page))
        record = new_record(
            document.id,
            _position(session, document, first_page),
            (first_page, last_page),
            Invoice(),
            model=None,
            sheet=page.label if page else None,
        )
        session.add(record)
        session.execute(
            delete(ValidationIssue).where(
                ValidationIssue.document_id == document.id,
                ValidationIssue.code == "no_invoice_found",
            )
        )
        session.flush()
        claim_pages(session, record)
        _check_again(session, document, [record])
        message = "Added an invoice by hand"
        _remember(session, document, record, "added", record.version, message, user_id)
    runtime.announce(document)
    return record.id


# --- Helpers -----------------------------------------------------------------


def _open(session: Session, record_id: UUID, version: int) -> tuple[Document, Record]:
    # The document is always locked before what belongs to it.
    document = session.scalar(
        select(Document)
        .join(Record, Record.document_id == Document.id)
        .where(Record.id == record_id)
        .with_for_update(of=Document)
    )
    record = session.get(Record, record_id, with_for_update=True)
    if document is None or record is None:
        raise NotFound("record_not_found", "This invoice does not exist any more.")
    _refuse_unfinished(document)
    if record.version != version:
        raise Conflict(
            "changed_meanwhile",
            "Someone else changed this invoice in the meantime. Load it again to see how.",
        )
    return document, record


def _refuse_unfinished(document: Document) -> None:
    if document.status in (DocumentStatus.QUEUED, DocumentStatus.PROCESSING):
        raise Conflict("still_processing", "This document is still being processed.")


def _reopen(record: Record) -> None:
    _decide(record, ReviewStatus.NEEDS_REVIEW, None, None)


def _decide(
    record: Record, status: ReviewStatus, user_id: UUID | None, now: datetime | None
) -> None:
    record.review_status = status
    record.reviewed_by = user_id
    record.reviewed_at = now


def _check_again(session: Session, document: Document, records: Sequence[Record]) -> None:
    ids = {record.id for record in records}
    related = checks.reported_beside(session, ids)
    checks.check(session, ids)
    checks.recheck(session, (related | checks.later_copies(session, ids)) - ids)
    checks.settle(session, document)


def _remember(
    session: Session,
    document: Document,
    record: Record,
    action: str,
    version: int,
    message: str,
    user_id: UUID | None,
) -> None:
    """``version`` is the one that was changed, which leads to the corrections made to it."""
    note(
        session,
        document,
        "review",
        message,
        user_id=user_id,
        record_id=str(record.id),
        action=action,
        version=version,
    )


def _name(record: Record) -> str:
    return record.invoice_number or f"the invoice on {place(record)}"


def _position(session: Session, document: Document, first_page: int) -> int:
    """At its page. If there is an invoice already, or in a workbook, behind all others."""
    of_document = Record.document_id == document.id
    at_page = select(Record.id).where(of_document, Record.position == first_page)
    if document.kind not in WORKBOOKS and session.scalar(at_page) is None:
        return first_page
    last = session.scalar(select(func.max(Record.position)).where(of_document)) or 0
    return max(last, AFTER_ALL) + 1


def _apply(invoice: Invoice, name: str, value: Any) -> tuple[Any, Any]:
    """Set one value and return the old and the new one, as they go into the history."""
    if name == "line_items":
        old = _values_of(invoice.line_items)
        invoice.line_items, places = _lines(value, invoice.line_items)
        new = zip(_values_of(invoice.line_items), places, strict=True)
        return old, [{**values, "was": was} for values, was in new]
    if name == "document_type":
        old_type = invoice.document_type
        if value not in tuple(DocumentType):
            raise Invalid("invalid_value", "This is not a kind of document.", name)
        invoice.document_type = DocumentType(value)
        invoice.looks_like = None  # whoever chooses the type has seen what the document says
        return old_type.value, invoice.document_type.value
    if name not in SCALAR_FIELDS:
        raise Invalid("unknown_field", f"There is no field called {name}.", name)
    before = getattr(invoice, name)
    parsed = _parse(name, value)
    after = type(before)(
        value=parsed,
        status=FieldStatus.MISSING if parsed is None else FieldStatus.CORRECTED,
        confidence=1.0,
        evidence=before.evidence,
    )
    setattr(invoice, name, after)
    return before.model_dump(mode="json")["value"], after.model_dump(mode="json")["value"]


def _parse(name: str, value: Any) -> str | date | Decimal | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if name in AMOUNT_FIELDS:
        return _amount(name, value)
    if name == "invoice_date":
        try:
            return date.fromisoformat(str(value))
        except ValueError:
            raise Invalid("invalid_value", "Use a date such as 2026-03-31.", name) from None
    text = " ".join(str(value).split())
    if len(text) > LONGEST_TEXT:
        raise Invalid("invalid_value", f"Use at most {LONGEST_TEXT} characters.", name)
    if name == "currency":
        text = text.upper()
        if text not in CURRENCY_CODES:
            raise Invalid("invalid_value", "Use a currency code such as EUR.", name)
    return text


def _amount(name: str, value: Any, places: int = 4) -> Decimal:
    try:
        number = Decimal(str(value))
        if number.is_finite() and abs(number) < TOO_LARGE:
            number = round(number, places) if _places(number) > places else number
            # The history shows a thousand as it was entered, but not as "1E+3".
            return Decimal(f"{number:f}")
    except InvalidOperation:
        pass
    raise Invalid("invalid_value", "Use an amount such as 1234.50.", name)


def _places(number: Decimal) -> int:
    exponent = number.as_tuple().exponent
    return -exponent if isinstance(exponent, int) else 0


def _values_of(items: Sequence[LineItem]) -> list[dict[str, Any]]:
    return [item.model_dump(mode="json", include=set(LINE_COLUMNS)) for item in items]


def _lines(value: Any, present: Sequence[LineItem]) -> tuple[list[LineItem], list[int | None]]:
    """The lines as they are now, and which of the present ones each of them was."""
    if not isinstance(value, list) or len(value) > MOST_LINES:
        raise Invalid("invalid_value", f"Send a list of at most {MOST_LINES} lines.", "line_items")
    items: list[LineItem] = []
    places: list[int | None] = []
    for index, entry in enumerate(value):
        try:
            line = Line.model_validate(entry)
        except ValidationError as error:
            where = ".".join(str(part) for part in error.errors()[0]["loc"])
            name = f"line_items.{index}.{where}"
            raise Invalid("invalid_value", "This line item is not complete.", name) from None
        if line.was is None:
            item = LineItem()
        elif 0 <= line.was < len(present):
            item = present[line.was].model_copy(deep=True)
        else:
            name = f"line_items.{index}.was"
            raise Invalid("invalid_value", "The invoice has no such line.", name)
        for column in LINE_COLUMNS:
            if column in line.model_fields_set:
                name = f"line_items.{index}.{column}"
                _enter(item, column, _cell(name, column, getattr(line, column)))
        items.append(item)
        places.append(line.was)
    return items, places


def _cell(name: str, column: str, value: Any) -> str | Decimal | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if column == "description":
        return " ".join(value.split())
    number = _amount(name, value, 6 if column == "unit_price" else 4)
    if column in LINE_RATES and not is_rate(number):
        raise Invalid("invalid_value", "Use a percentage between 0 and 100.", name)
    return number


def _enter(item: LineItem, column: str, value: str | Decimal | None) -> None:
    """A person answers for what they changed, and for what was unclear until they sent it."""
    if value is None:
        item.status.pop(column, None)
    elif column in item.status or value != getattr(item, column):
        item.status[column] = FieldStatus.CORRECTED
    setattr(item, column, value)
