"""What is printed on an invoice, and so the correct answer for whoever reads it.

The answer holds what is *printed*: a deliberately wrong total is labelled with the wrong
total, and what the checks have to find is listed in ``expected_issues``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

CENT = Decimal("0.01")


@dataclass(frozen=True)
class Party:
    name: str
    address: tuple[str, ...]
    email: str
    phone: str
    tax_id: str


@dataclass(frozen=True)
class Item:
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


@dataclass(frozen=True)
class InvoiceSpec:
    template: str
    number: str | None
    issued: date | None
    due: date
    supplier: Party
    customer: Party | None
    currency: str
    symbol: str
    items: tuple[Item, ...]
    tax_rate: Decimal
    subtotal: Decimal | None
    tax: Decimal | None
    total: Decimal | None
    discount: Decimal = Decimal(0)
    shipping: Decimal = Decimal(0)
    comma_decimals: bool = False
    date_format: str = "%Y-%m-%d"
    months: tuple[str, ...] = ()
    document_type: str = "invoice"
    expected_issues: frozenset[str] = field(default_factory=frozenset)

    @property
    def net(self) -> Decimal | None:
        """What a ledger books: the amount that the tax is added to."""
        if self.subtotal is not None:
            return self.subtotal - self.discount + self.shipping
        return None if self.total is None else self.total - (self.tax or 0)

    def money(self, value: Decimal, symbol: bool = True) -> str:
        text = f"{value:,.2f}"
        if self.comma_decimals:
            text = text.translate(str.maketrans(",.", ".,"))
            return f"{text} {self.symbol}" if symbol else text
        return f"{self.symbol}{text}" if symbol else text

    def day(self, value: date) -> str:
        form = self.date_format
        if self.months:
            form = form.replace("%B", "%b").replace("%b", self.months[value.month - 1])
        return value.strftime(form)

    def label(self) -> dict:
        """The correct answer, as printed on the document."""

        def text(value: Decimal | None) -> str | None:
            return None if value is None else str(value.quantize(CENT))

        return {
            "document_type": self.document_type,
            "invoice_number": self.number,
            "invoice_date": self.issued.isoformat() if self.issued else None,
            "supplier_name": self.supplier.name,
            "customer_name": self.customer.name if self.customer else None,
            "currency": self.currency,
            "subtotal": text(self.subtotal),
            "tax": text(self.tax),
            "total": text(self.total),
            "line_items": [
                {
                    "description": item.description,
                    "quantity": str(item.quantity),
                    "unit_price": None if self.template == "receipt" else str(item.unit_price),
                    "amount": text(item.amount),
                }
                for item in self.items
            ],
            "expected_issues": sorted(self.expected_issues),
        }
