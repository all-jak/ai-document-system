"""The invoice as the rest of the system sees it, whichever model read it."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field


class DocumentType(StrEnum):
    INVOICE = "invoice"
    CREDIT_NOTE = "credit_note"
    RECEIPT = "receipt"
    LEDGER_ENTRY = "ledger_entry"
    """One row of a spreadsheet that lists many invoices."""


class Lookalike(StrEnum):
    """What else a document may be that looks like an invoice. A person decides what to do."""

    PRO_FORMA = "pro_forma"
    QUOTATION = "quotation"
    ORDER = "order"
    ORDER_CONFIRMATION = "order_confirmation"
    DELIVERY_NOTE = "delivery_note"
    STATEMENT = "statement"
    REMINDER = "reminder"
    CORRECTION = "correction"
    """Takes the place of an earlier invoice, or changes it by what it says."""
    DRAFT = "draft"
    CANCELLED = "cancelled"
    OTHER = "other"


class FieldStatus(StrEnum):
    FOUND = "found"
    UNCERTAIN = "uncertain"
    """Read from the document, but it could reasonably be something else."""
    INVALID = "invalid"
    """Printed in the document, but not a readable value."""
    REJECTED = "rejected"
    """Named by the AI model but not printed in the document, so withheld."""
    MISSING = "missing"
    CORRECTED = "corrected"
    """Entered by a person."""


class Evidence(BaseModel):
    """Where a value was read, so a person can check it at a glance."""

    model_config = ConfigDict(frozen=True)

    page: int = Field(ge=1)
    quote: str
    """The text exactly as printed."""
    box: tuple[float, float, float, float] | None = None
    """Left, top, right, bottom as fractions of the page size."""
    cell: str | None = None
    """Spreadsheet address, for documents that have cells."""


class Extracted[T](BaseModel):
    """A value together with how far it can be trusted."""

    value: T | None = None
    status: FieldStatus = FieldStatus.MISSING
    confidence: float = Field(default=0.0, ge=0, le=1)
    evidence: Evidence | None = None
    note: str | None = None

    @classmethod
    def missing(cls) -> Self:
        return cls()


class LineItem(BaseModel):
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    discount_rate: Decimal | None = None
    discount: Decimal | None = None
    """What is taken off this line, in percent or as an amount. Seldom are both printed."""
    tax_rate: Decimal | None = None
    """Percent, so 20 means 20%."""
    tax: Decimal | None = None
    amount: Decimal | None = None
    """What the line comes to: with its tax or without it, as the invoice prints it."""
    evidence: Evidence | None = None
    status: dict[str, FieldStatus] = Field(default_factory=dict)
    """Of the values that are more than just found: unclear in print, withheld because they are not
    printed there, or entered by a person."""
    note: str | None = None
    """Why some of it may be wrong."""


class TaxLine(BaseModel):
    """One tax as it is printed. All of them together are the tax of the invoice."""

    rate: Decimal | None = None
    """Percent, so 20 means 20%."""
    amount: Decimal | None = None
    included: bool = False
    """Whether it says that the prices include it already."""


class Invoice(BaseModel):
    document_type: DocumentType = DocumentType.INVOICE
    looks_like: Lookalike | None = None
    """What the document says it is, if that is no ordinary invoice, credit note or receipt."""
    other_documents: list[str] = Field(default_factory=list)
    """Names for those that share the page with this one. They were not read."""
    invoice_number: Extracted[str] = Field(default_factory=Extracted[str])
    invoice_date: Extracted[date] = Field(default_factory=Extracted[date])
    supplier_name: Extracted[str] = Field(default_factory=Extracted[str])
    customer_name: Extracted[str] = Field(default_factory=Extracted[str])
    currency: Extracted[str] = Field(default_factory=Extracted[str])
    subtotal: Extracted[Decimal] = Field(default_factory=Extracted[Decimal])
    tax: Extracted[Decimal] = Field(default_factory=Extracted[Decimal])
    total: Extracted[Decimal] = Field(default_factory=Extracted[Decimal])
    discount: Extracted[Decimal] = Field(default_factory=Extracted[Decimal])
    shipping: Extracted[Decimal] = Field(default_factory=Extracted[Decimal])
    """Delivery, service and other charges printed between subtotal and total."""
    tax_lines: list[TaxLine] = Field(default_factory=list)
    """Kept to compare every tax with its rate. A correction changes only ``tax``."""
    other_totals: list[Extracted[Decimal]] = Field(default_factory=list)
    """What further rows of a list state as the total of the same invoice."""
    line_items: list[LineItem] = Field(default_factory=list)


TEXT_FIELDS = ("invoice_number", "supplier_name", "customer_name", "currency")
AMOUNT_FIELDS = ("subtotal", "tax", "total", "discount", "shipping")
SCALAR_FIELDS = (*TEXT_FIELDS, "invoice_date", *AMOUNT_FIELDS)
LINE_COLUMNS = (
    "description",
    "quantity",
    "unit_price",
    "discount_rate",
    "discount",
    "tax_rate",
    "tax",
    "amount",
)
LINE_RATES = ("discount_rate", "tax_rate")
"""In percent. All other numbers of a line are amounts or a quantity."""
