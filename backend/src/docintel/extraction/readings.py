"""What was read from a document: printed text and where it stands.

Reading neither calculates nor converts. Turning "1.234,50" into a number happens once, in
:mod:`docintel.extraction.interpret`, wherever the text came from.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

from docintel.domain.dates import Order
from docintel.domain.invoice import DocumentType, Lookalike
from docintel.pipeline.layout import Box


@dataclass(frozen=True)
class Reading:
    """Text found for one field, exactly as printed."""

    text: str
    page: int
    box: Box | None = None
    cell: str | None = None
    confidence: float = 1.0
    """How sure it is that this is the right text for the field."""
    legibility: float = 1.0
    """How sure OCR is of the least legible word. Always 1 for text that was never a picture."""
    doubt: str | None = None
    """Why it may be wrong all the same. Sums that add up don't settle that."""


@dataclass(frozen=True)
class RawTax:
    amount: Reading
    rate: Reading | None = None
    included: bool = False
    """Whether the prices of the document contain this tax already."""


@dataclass(frozen=True)
class RawLine:
    description: Reading | None = None
    quantity: Reading | None = None
    unit_price: Reading | None = None
    discount: Reading | None = None
    discount_rate: Reading | None = None
    tax_rate: tuple[Reading, ...] = ()
    tax: tuple[Reading, ...] = ()
    """One for each tax. Some countries have two, in columns of their own."""
    amount: Reading | None = None
    doubt: str | None = None
    rejected: Mapping[str, str] = field(default_factory=dict)
    """Values that the model gave although they are not printed there, by column."""


@dataclass
class RawInvoice:
    document_type: DocumentType = DocumentType.INVOICE
    looks_like: Lookalike | None = None
    other_documents: tuple[str, ...] = ()
    """What the model calls those that share the pages with this one."""
    invoice_number: Reading | None = None
    invoice_date: Reading | None = None
    date_order: Order | None = None
    iso_date: date | None = None
    """What the printed date means, according to the model: whether day or month comes first in
    the country of the supplier, and which day it is."""
    supplier_name: Reading | None = None
    customer_name: Reading | None = None
    currency: Reading | None = None
    currency_code: str | None = None
    """The currency that the printed sign or word means, according to the model."""
    subtotal: Reading | None = None
    discount: Reading | None = None
    charges: tuple[Reading, ...] = ()
    """One for each printed charge, such as freight and what was rounded off."""
    taxes: tuple[RawTax, ...] = ()
    """One for each printed tax. They are added up later."""
    total: Reading | None = None
    lines: list[RawLine] = field(default_factory=list)
    rejected: dict[str, str] = field(default_factory=dict)
    """Values that the model gave although they are not printed in the document, by field."""
