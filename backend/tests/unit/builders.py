"""Small builders so each test states only what matters to it."""

from datetime import date
from decimal import Decimal

from docintel.domain.invoice import (
    DocumentType,
    Evidence,
    Extracted,
    FieldStatus,
    Invoice,
    LineItem,
    TaxLine,
)
from docintel.domain.reconcile import Entry


def found(value, confidence=0.95, quote=None):
    if value is None:
        return Extracted.missing()
    return Extracted(
        value=value,
        status=FieldStatus.FOUND,
        confidence=confidence,
        evidence=Evidence(page=1, quote=quote or str(value)),
    )


def line(description="Paper", quantity="2", unit_price="50.00", amount="100.00", **more):
    """``more`` are a ``discount`` or ``tax``, each as an amount or as a ``…_rate`` in percent."""
    numbers = {"quantity": quantity, "unit_price": unit_price, "amount": amount, **more}
    return LineItem(
        description=description,
        **{name: None if text is None else Decimal(text) for name, text in numbers.items()},
    )


def tax_line(rate=None, amount=None, included=False):
    return TaxLine(
        rate=None if rate is None else Decimal(rate),
        amount=None if amount is None else Decimal(amount),
        included=included,
    )


DEFAULTS = {
    "invoice_number": "INV-1001",
    "invoice_date": date(2026, 3, 14),
    "supplier_name": "Acme Trading Ltd",
    "customer_name": "Globex Corporation",
    "currency": "USD",
    "subtotal": Decimal("100.00"),
    "tax": Decimal("10.00"),
    "total": Decimal("110.00"),
}


def invoice(
    document_type=DocumentType.INVOICE,
    line_items=None,
    tax_lines=(),
    looks_like=None,
    **overrides,
):
    values = {**DEFAULTS, **overrides}
    fields = {
        name: value if isinstance(value, Extracted) else found(value)
        for name, value in values.items()
    }
    return Invoice(
        document_type=document_type,
        looks_like=looks_like,
        line_items=[line()] if line_items is None else line_items,
        tax_lines=list(tax_lines),
        **fields,
    )


def entry(id="a", **overrides):
    values = {**DEFAULTS, **overrides}
    return Entry(id=id, **values)
