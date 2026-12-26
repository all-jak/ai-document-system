"""A stand-in for the AI model that knows the documents the tests make.

Whoever makes a file says what is printed on it, as a :class:`Paper`. The stand-in finds out
which paper it is shown and answers from that description. It is right because it was told, so
nothing that is tested with it says how well a real model reads.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP
from typing import Any

from evaluation.drawing import printable
from evaluation.invoices import CENT, InvoiceSpec
from evaluation.layouts import LAYOUTS
from rapidfuzz import fuzz

from docintel.domain.dates import order_in, parse_date
from tests.support.ai import (
    Asked,
    at,
    column_at,
    invoice_answer,
    item_at,
    list_at,
    sheet_answer,
    tax_at,
)


@dataclass(frozen=True)
class Goods:
    description: str
    amount: str | None = None
    quantity: str | None = None
    unit_price: str | None = None


@dataclass(frozen=True)
class Paper:
    """What is printed on a document, each value the way it stands there."""

    number: str | None = None
    title: str | None = None
    """What it calls itself, where that tells it from another one with the same values."""
    supplier: str | None = None
    customer: str | None = None
    day: str | None = None
    iso: str | None = None
    """The same day by ISO 8601, if it isn't printed like that."""
    currency: str | None = None
    code: str | None = None
    """Its three letters, if they aren't what is printed."""
    items: tuple[Goods, ...] = ()
    subtotal: str | None = None
    discount: str | None = None
    charges: tuple[str, ...] = ()
    taxes: tuple[tuple[str, str | None], ...] = ()
    """The amounts, each with its rate."""
    total: str | None = None
    kind: str = "invoice"
    doubts: dict[str, str] = field(default_factory=dict, hash=False)
    """What the stand-in is not sure about, by the name of the field."""

    def values(self) -> list[str]:
        amounts = (self.subtotal, self.discount, *self.charges, self.total)
        taxes = (amount for amount, _ in self.taxes)
        goods = (text for one in self.items for text in (one.description, one.amount))
        names = (self.number, self.title, self.supplier, self.customer, self.day)
        return [text for text in (*names, *amounts, *taxes, *goods) if text]


KNOWN: dict[Paper, None] = {}
"""All papers that were made so far, without repetition and in their order."""


def know(*papers: Paper) -> None:
    KNOWN.update(dict.fromkeys(papers))


def paper_of(spec: InvoiceSpec) -> Paper:
    """What the layouts of our own print of an invoice."""

    def money(value, *, symbol: bool = True) -> str | None:
        return printable(spec.money(value, symbol)) if value is not None else None

    tax = spec.tax
    taxes = [] if tax is None else [(money(tax), f"{spec.tax_rate}%")]
    if tax is not None and LAYOUTS[spec.template].two_taxes:
        half = (tax / 2).quantize(CENT, ROUND_HALF_UP)
        taxes = [(money(part), f"{spec.tax_rate / 2}%") for part in (half, tax - half)]
    return Paper(
        number=spec.number,
        supplier=printable(spec.supplier.name),
        customer=printable(spec.customer.name) if spec.customer else None,
        day=printable(spec.day(spec.issued)) if spec.issued else None,
        iso=spec.issued.isoformat() if spec.issued else None,
        currency=printable(spec.symbol).strip(),
        code=spec.currency,
        items=tuple(_goods(spec, item, money) for item in spec.items),
        subtotal=money(spec.subtotal),
        discount=f"-{money(spec.discount)}" if spec.discount else None,
        charges=(money(spec.shipping),) if spec.shipping else (),
        taxes=tuple(taxes),
        total=money(spec.total),
        kind=spec.document_type,
    )


def _goods(spec: InvoiceSpec, item, money) -> Goods:
    amount, quantity = money(item.amount, symbol=False), str(item.quantity)
    if spec.template == "receipt":
        cut = f"{quantity} x {item.description}"[:34].removeprefix(f"{quantity} x ")
        return Goods(cut, amount, quantity)
    return Goods(item.description, amount, quantity, money(item.unit_price, symbol=False))


# --- Finding out which paper it is --------------------------------------------------


def _has(text: str, value: str) -> bool:
    """Whether it is there as a whole, and not only as a part of a longer word or number."""
    return value in text and bool(re.search(rf"(?<![\w.,]){re.escape(value)}(?!\w|[.,]\d)", text))


def _recognise(text: str) -> Paper | None:
    def match(paper: Paper) -> tuple[float, int]:
        found = [_has(text, value) for value in paper.values()]
        return sum(found) / len(found), len(found)

    best = max(KNOWN, key=match, default=None)
    return best if best and match(best)[0] >= 0.5 else None


# --- Answering ----------------------------------------------------------------------


def answer(asked: Asked) -> dict[str, Any]:
    match asked.task:
        case "invoice":
            return _read(asked.text)
        case "pages":
            return {"pages": list(_divide(asked.text))}
        case "sheet":
            return _explain(asked.text)
        case _:
            raise AssertionError(f"what is it to say to this? {asked.instructions[:80]}")


_LINE = re.compile(r"^(\d+): (.*)$", re.MULTILINE)
_PAGE = re.compile(r'<page number="(\d+)">\n(.*?)</page>', re.DOTALL)


class _Lines:
    def __init__(self, text: str) -> None:
        self._lines = {int(number): line for number, line in _LINE.findall(text)}

    def find(self, value: str, *, after: int = 0, last: bool = False) -> int | None:
        """The line that has the value, or on a scan the one that comes closest."""
        rows = {number: line for number, line in self._lines.items() if number > after}
        exact = [number for number, line in rows.items() if _has(line, value)]
        if exact:
            return exact[-1 if last else 0]
        alike = {number: fuzz.partial_ratio(value, line) for number, line in rows.items()}
        best = max(alike, key=alike.__getitem__, default=None)
        return best if best and alike[best] >= 75 else None

    def has(self, line: int | None, value: str) -> bool:
        return line is not None and value in self._lines[line]


def _read(text: str) -> dict[str, Any]:
    paper = _recognise(text)
    if paper is None:
        return invoice_answer(document_type="other")
    lines = _Lines(text)

    def value(name: str, printed: str | None, *, last: bool = False, **more: object):
        line = lines.find(printed, last=last) if printed else None
        return at(line, printed, paper.doubts.get(name), **more) if printed and line else None

    total = value("total", paper.total, last=True)
    beside = total["line"] if total else None
    currency = value("currency", paper.currency, code=paper.code or paper.currency)
    if currency and paper.currency and lines.has(beside, paper.currency):
        currency["line"] = beside
    return invoice_answer(
        document_type=paper.kind,
        invoice_number=value("invoice_number", paper.number),
        invoice_date=value("invoice_date", paper.day, **_day(paper)),
        supplier_name=value("supplier_name", paper.supplier),
        customer_name=value("customer_name", paper.customer),
        currency=currency,
        line_items=list(_items(paper, lines)),
        subtotal=value("subtotal", paper.subtotal, last=paper.subtotal != paper.total),
        discount=value("discount", paper.discount, last=True),
        charges=[one for text in paper.charges if (one := value("charges", text, last=True))],
        taxes=[
            tax_at(line, amount, rate)
            for amount, rate in paper.taxes
            if (line := lines.find(amount, last=True))
        ],
        total=total,
    )


def _day(paper: Paper) -> dict[str, str | None]:
    """What the printed day means."""
    iso = paper.iso or _iso(paper.day)
    countries = (country for country in ("GB", "US") if _is(paper.day, country, iso))
    return {"country": next(countries, None), "iso": iso}


def _is(day: str | None, country: str, iso: str | None) -> bool:
    read = parse_date(day or "", order_in(country))
    return read is not None and read.value.isoformat() == iso


def _iso(day: str | None) -> str | None:
    try:
        return date.fromisoformat(day or "").isoformat()
    except ValueError:
        return None


def _items(paper: Paper, lines: _Lines) -> Iterator[dict[str, Any]]:
    before = 0
    for one in paper.items:
        if line := lines.find(one.description, after=before):
            before = line
            cells = {"quantity": one.quantity, "unit_price": one.unit_price, "amount": one.amount}
            yield item_at(line, one.description, **cells)


def _divide(text: str) -> Iterator[dict[str, Any]]:
    """A document starts where its number is printed. Pages without one go on with the last."""
    for page, content in _PAGE.findall(text.partition("The pages to divide:")[2]):
        numbers = (paper.number for paper in KNOWN if paper.number)
        number = next((number for number in numbers if _has(content, number)), None)
        yield {"page": int(page), "number": number, "starts": number is not None}


HOLDS = {
    "Invoice No": "invoice_number",
    "Invoice Date": "invoice_date",
    "Date": "invoice_date",
    "Supplier": "supplier_name",
    "Customer": "customer_name",
    "Currency": "currency",
    "Net Amount": "subtotal",
    "Net": "subtotal",
    "VAT": "tax",
    "Gross Amount": "total",
    "Total": "total",
}
"""The headings of the lists that the tests make, and what is in the columns below them."""


def _explain(text: str) -> dict[str, Any]:
    rows = {
        int(number): dict(cell.split("=", 1) for cell in line.split(" | ") if "=" in cell)
        for number, line in _LINE.findall(text)
    }
    headings = next((row for row, cells in rows.items() if _is_heading(cells)), None)
    if headings is None:
        return sheet_answer(kind="document" if _recognise(text) else "other")
    columns = [
        column_at(letter, HOLDS[title])
        for letter, title in rows[headings].items()
        if title in HOLDS
    ]
    sums = [row for row, cells in rows.items() if row > headings and "Total" in cells.values()]
    return sheet_answer(list_at(headings + 1, *columns), other_rows=sums)


def _is_heading(cells: dict[str, str]) -> bool:
    return sum(title in HOLDS for title in cells.values()) >= 2
