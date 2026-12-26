"""Invoices as they are stored."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, or_, select

from docintel.db.models import Correction, Record, RecordLine
from docintel.db.types import ReviewStatus
from docintel.domain.identity import company_key, number_key
from docintel.domain.invoice import LINE_COLUMNS, Invoice, LineItem

AFTER_ALL = 1_000_000_000
"""Positions from here on are for invoices that were typed in for a workbook, or for a page that
has one already. No row and no page comes after them."""
_NOT_IN_FIELDS = {"document_type", "line_items"}


def new_record(
    document_id: UUID,
    position: int,
    pages: tuple[int, int],
    invoice: Invoice,
    model: str | None,
    *,
    sheet: str | None = None,
    row: int | None = None,
) -> Record:
    record = Record(
        document_id=document_id,
        position=position,
        first_page=pages[0],
        last_page=pages[1],
        sheet=sheet,
        row=row,
        model=model,
    )
    write(record, invoice)
    return record


def worked_on() -> ColumnElement[bool]:
    """Whether a person typed an invoice in, corrected it or decided on it."""
    return or_(
        Record.model.is_(None),
        Record.review_status.in_((ReviewStatus.APPROVED, ReviewStatus.REJECTED)),
        select(Correction.id).where(Correction.record_id == Record.id).exists(),
    )


def place(record: Record) -> str:
    """Where a person finds it in its file. How sheets are cut into pages is our affair."""
    parts = [f"sheet {record.sheet}"] if record.sheet else []
    parts += [f"row {record.row}"] if record.row else []
    return ", ".join(parts) or f"page {record.first_page}"


def write(record: Record, invoice: Invoice) -> None:
    """Store an invoice in a record: complete as JSON, and as columns for searching."""
    record.document_type = invoice.document_type
    record.fields = invoice.model_dump(mode="json", exclude=_NOT_IN_FIELDS)
    record.invoice_number = invoice.invoice_number.value
    record.number_key = number_key(invoice.invoice_number.value)
    record.invoice_date = invoice.invoice_date.value
    record.supplier_name = invoice.supplier_name.value
    record.supplier_key = company_key(invoice.supplier_name.value)
    record.customer_name = invoice.customer_name.value
    record.currency = invoice.currency.value
    record.subtotal = invoice.subtotal.value
    record.tax = invoice.tax.value
    record.total = invoice.total.value
    record.lines = _lines(invoice.line_items)


def _lines(items: Sequence[LineItem]) -> list[RecordLine]:
    return [
        RecordLine(
            position=index,
            **{column: getattr(item, column) for column in LINE_COLUMNS},
            evidence=item.evidence.model_dump(mode="json") if item.evidence else None,
            status={column: status.value for column, status in item.status.items()},
            note=item.note,
        )
        for index, item in enumerate(items, 1)
    ]


def to_invoice(record: Record, *, with_lines: bool = True) -> Invoice:
    items: list[dict[str, Any]] = [
        {column: getattr(line, column) for column in (*LINE_COLUMNS, "evidence", "status", "note")}
        for line in (record.lines if with_lines else ())
    ]
    return Invoice.model_validate(
        {**record.fields, "document_type": record.document_type, "line_items": items}
    )
