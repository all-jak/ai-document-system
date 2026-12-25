"""Copying the invoices out of a list.

What its columns hold was said for the list as a whole (see :mod:`docintel.extraction.sheets`).
Here, every cell of a row gets its type, by the same means as what is printed on paper.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Container, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import cached_property

from docintel.domain.amounts import are_shares, decimal_mark, is_rate, parse_rate
from docintel.domain.currency import mark_in, meanings, minor_unit
from docintel.domain.dates import Order, date_order, parse_date
from docintel.domain.invoice import (
    DocumentType,
    Evidence,
    Extracted,
    FieldStatus,
    Invoice,
    LineItem,
    TaxLine,
)
from docintel.extraction.answers import ListAnswer, ListCurrency, SheetAnswer
from docintel.extraction.interpret import (
    INFERRED,
    UNCLEAR,
    either_day,
    parse_quantity,
    read_amount,
    read_as,
    read_currency,
)
from docintel.extraction.readings import Reading
from docintel.pipeline.spreadsheet import Cell, Sheet, address_of, column_of, page_of, row_of

_TEXTS = ("invoice_number", "supplier_name", "customer_name")
_AMOUNTS = {
    "subtotal": ("subtotal", "item_net_amount"),
    "discount": ("discount", None),
    "shipping": ("charges", None),
    "tax": ("tax", "item_tax"),
    "total": ("total", "item_gross_amount"),
}
"""The column that holds an amount of an invoice, and the one to add up if only lines have it."""
_NUMBERS = {
    "quantity": ("item_quantity",),
    "unit_price": ("item_unit_price",),
    "discount_rate": ("item_discount_rate",),
    "discount": ("item_discount",),
    "tax_rate": ("item_tax_rate",),
    "tax": ("item_tax",),
    "amount": ("item_net_amount", "item_gross_amount"),
}
"""The columns that hold the numbers of a line. The first one that is filled counts."""
_OF_LINES = "item_"
_MONEY = (
    "total",
    "subtotal",
    "tax",
    "charges",
    "discount",
    "item_gross_amount",
    "item_net_amount",
    "item_unit_price",
    "item_tax",
    "item_discount",
)
_ORDERS: dict[str | None, Order] = {"day_first": "dmy", "month_first": "mdy"}

type _Cells = dict[str, list[Cell]]
"""The filled cells of a row, by what they hold."""


@dataclass
class Entry:
    """One invoice of a list."""

    row: int
    """The first one that is about it, counted from 1 as spreadsheets do."""
    cells: _Cells = field(default_factory=dict)
    """What the rows say about the invoice as a whole. The first one that says something counts."""
    lines: list[tuple[int, _Cells]] = field(default_factory=list)
    """What they say about a line item, each with its row."""
    other_totals: list[Cell] = field(default_factory=list)

    def add(self, row: int, cells: _Cells) -> None:
        whole = {held: found for held, found in cells.items() if not held.startswith(_OF_LINES)}
        if "total" in self.cells:
            self.other_totals += whole.get("total", [])
        self.cells = whole | self.cells
        if line := {held: found for held, found in cells.items() if held.startswith(_OF_LINES)}:
            self.lines.append((row, line))

    def agrees_with(self, cells: _Cells, *names: str) -> bool:
        """Whether a row says nothing else than this invoice, as far as both say something."""
        both = [name for name in names if name in cells and name in self.cells]
        return all(cells[name][0].text == self.cells[name][0].text for name in both)


def lists_in(sheet: Sheet, first_page: int, plan: SheetAnswer) -> list[InvoiceList]:
    """The lists of a sheet, each of which ends where the next one starts."""
    others = {*plan.other_rows}
    ends = [*(one.first_row for one in plan.lists[1:]), len(sheet.rows) + 1]
    return [
        InvoiceList(sheet, first_page, one, [*range(one.first_row, end)], others)
        for one, end in zip(plan.lists, ends, strict=True)
    ]


class InvoiceList:
    def __init__(
        self,
        sheet: Sheet,
        first_page: int,
        plan: ListAnswer,
        rows: Sequence[int],
        others: Container[int],
    ) -> None:
        self._sheet = sheet
        self._first_page = first_page
        self._plan = plan
        self._rows = [row for row in rows if row not in others]
        self.columns: defaultdict[str, list[int]] = defaultdict(list)
        self.doubts: dict[int, str] = {}
        for column in plan.columns:
            index = column_of(column.column)
            self.columns[column.holds].append(index)
            if column.doubt:
                self.doubts[index] = column.doubt

    # --- Which rows belong together ---

    @cached_property
    def entries(self) -> list[Entry]:
        entries: list[Entry] = []
        known: defaultdict[str, list[Entry]] = defaultdict(list)
        for row in self._rows:
            cells = self._cells(row)
            if not cells:
                continue
            number = cells["invoice_number"][0].text if "invoice_number" in cells else None
            entry = None
            if self._plan.one_row_is == "line_item":
                same, names = (known[number], ()) if number else (entries[-1:], ("invoice_date",))
                names = ("supplier_name", "customer_name", *names)
                entry = next((one for one in same if one.agrees_with(cells, *names)), None)
            if entry is None:
                entry = Entry(row)
                entries.append(entry)
                if number:
                    known[number].append(entry)
            entry.add(row, cells)
        return entries

    def _cells(self, row: int) -> _Cells:
        cells = self._sheet.rows[row - 1]
        found = {
            held: [cells[index] for index in indexes if index < len(cells) and cells[index].text]
            for held, indexes in self.columns.items()
        }
        return {held: filled for held, filled in found.items() if filled}

    # --- What a column says about its values ---

    def _column(self, *held: str) -> Iterator[Cell]:
        indexes = [index for name in held if name in self.columns for index in self.columns[name]]
        for row in self._rows:
            cells = self._sheet.rows[row - 1]
            yield from (cells[index] for index in indexes if index < len(cells))

    def _texts(self, *held: str) -> Iterator[str]:
        return (cell.text for cell in self._column(*held) if isinstance(cell.value, str))

    @cached_property
    def mark(self) -> str | None:
        return decimal_mark(self._texts(*_MONEY))

    @cached_property
    def order(self) -> Order | None:
        return date_order(self._texts("invoice_date"))

    @cached_property
    def order_by_model(self) -> Order | None:
        return _ORDERS.get(self._plan.date_order)

    @cached_property
    def shares(self) -> set[str]:
        """The columns of percentages that are stored as workbooks do it: 20 % as 0.2."""
        rates = ("tax_rate", "discount_rate", "item_tax_rate", "item_discount_rate")
        return {
            held
            for held in rates
            if are_shares(_rate(cell) for cell in self._column(held) if "%" not in cell.text)
        }

    # --- Currencies ---

    def code_in(self, text: str) -> str | None:
        """What a sign in this text means, if the model has seen it."""
        signs = sorted(self._plan.currencies, key=lambda sign: len(sign.text), reverse=True)
        return next((sign.code for sign in signs if _has_sign(text, sign.text.strip())), None)

    def is_currency(self, words: str) -> bool:
        return bool(meanings(words) or self.code_in(words))

    @cached_property
    def currency(self) -> ListCurrency | None:
        """The one in a title or a heading. That of the total counts more than others."""
        above = [one for one in self._plan.currencies if row_of(one.cell) < self._plan.first_row]
        amounts = [index for held in _MONEY if held in self.columns for index in self.columns[held]]
        places = {index: place for place, index in enumerate(amounts)}
        return min(
            above, key=lambda one: places.get(column_of(one.cell), len(places)), default=None
        )

    def page_of(self, row: int) -> int:
        return page_of(self._first_page, row)

    def read(self, entry: Entry) -> Invoice:
        """The invoice with typed values. A cell that can't be read keeps its text as evidence."""
        read = _Reader(self, entry)
        invoice = Invoice(document_type=DocumentType.LEDGER_ENTRY)
        for name in _TEXTS:
            setattr(invoice, name, read.text(name))
        for name in _AMOUNTS:
            setattr(invoice, name, read.amount(name))
        invoice.invoice_date = read.issued()
        invoice.currency = read.currency
        if (rate := read.number("tax_rate")) is not None:
            invoice.tax_lines = [TaxLine(rate=rate, amount=invoice.tax.value)]
        if invoice.discount.value is not None:
            invoice.discount.value = abs(invoice.discount.value)
        elif (rate := read.number("discount_rate")) is not None:
            invoice.discount = read.discount_of(invoice, rate)
        invoice.line_items = [read.line(row, cells) for row, cells in entry.lines]
        others = {other.value: other for other in read.other_totals()}
        others.pop(invoice.total.value, None)
        invoice.other_totals = list(others.values())
        return invoice


def _has_sign(text: str, sign: str) -> bool:
    """Whether a sign is in a text, and not only as a part of a word or of a longer sign."""
    letter = r"[^\W\d_]"
    pattern = rf"(?<!{letter}){re.escape(sign)}(?!{letter})"
    return re.search(pattern, text, re.IGNORECASE) is not None


def _rate(cell: Cell) -> Decimal | None:
    return cell.value if isinstance(cell.value, Decimal) else parse_rate(cell.text.strip("-−– "))


class _Reader:
    """Gives the cells of one invoice their types."""

    def __init__(self, of: InvoiceList, entry: Entry) -> None:
        self._list = of
        self._entry = entry

    def _evidence(self, address: str, quote: str) -> Evidence:
        return Evidence(page=self._list.page_of(row_of(address)), quote=quote, cell=address)

    def _found[T](
        self, kind: type[Extracted[T]], cell: Cell, value: T | None, quote: str | None = None
    ) -> Extracted[T]:
        found = kind(
            value=value,
            status=FieldStatus.INVALID if value is None else FieldStatus.FOUND,
            confidence=1.0,
            evidence=self._evidence(cell.address, quote or cell.text),
        )
        doubt = self._list.doubts.get(column_of(cell.address))
        if doubt and value is not None:
            found.status, found.confidence, found.note = FieldStatus.UNCERTAIN, UNCLEAR, doubt
        return found

    def _missing[T](
        self, kind: type[Extracted[T]], held: str, row: int | None = None
    ) -> Extracted[T]:
        """If the list has a column for it, there is an empty cell to point at."""
        if held not in self._list.columns:
            return kind()
        address = address_of((row or self._entry.row) - 1, self._list.columns[held][0])
        return kind(evidence=self._evidence(address, ""))

    def _cell(self, held: str) -> Cell | None:
        return next(iter(self._entry.cells.get(held, ())), None)

    def text(self, held: str) -> Extracted[str]:
        cell = self._cell(held)
        if cell is None:
            return self._missing(Extracted[str], held)
        return self._found(Extracted[str], cell, cell.text)

    def issued(self) -> Extracted[date]:
        cell = self._cell("invoice_date")
        if cell is None:
            return self._missing(Extracted[date], "invoice_date")
        if isinstance(cell.value, date):
            return self._found(Extracted[date], cell, cell.value)
        order = self._list.order or self._list.order_by_model
        parsed = parse_date(cell.text, order)
        found = self._found(Extracted[date], cell, parsed.value if parsed else None)
        if found.status is not FieldStatus.FOUND or parsed is None:
            return found
        if parsed.alternative:
            found.status, found.confidence = FieldStatus.UNCERTAIN, UNCLEAR
            found.note = either_day(parsed.value, parsed.alternative)
        elif (open_ := parse_date(cell.text, self._list.order)) and open_.alternative:
            found.confidence, found.note = INFERRED, read_as(cell.text, parsed.value)
        return found

    # --- Money ---

    @cached_property
    def currency(self) -> Extracted[str]:
        """From its own column, or beside one of the amounts, or above the list."""
        own = self._cell("currency")
        if own:
            return self._currency_in(own)
        rows = [self._entry.cells, *(line for _, line in self._entry.lines[:1])]
        for cell in (cell for cells in rows for held in _MONEY for cell in cells.get(held, ())):
            if isinstance(cell.value, str) and (
                self._list.code_in(cell.text) or meanings(cell.text)
            ):
                return self._currency_in(cell)
        if above := self._list.currency:
            page = self._list.page_of(row_of(above.cell))
            return read_currency(Reading(above.text, page, cell=above.cell), above.code)
        return self._missing(Extracted[str], "currency")

    def _currency_in(self, cell: Cell) -> Extracted[str]:
        page = self._list.page_of(row_of(cell.address))
        doubt = (
            self._list.doubts.get(column_of(cell.address))
            if cell is self._cell("currency")
            else None
        )
        reading = Reading(cell.text, page, cell=cell.address, doubt=doubt)
        return read_currency(reading, self._list.code_in(cell.text))

    def _number(self, held: str, cell: Cell) -> Decimal | None:
        if held.endswith("_rate"):
            rate = _rate(cell)
            if rate is not None and held in self._list.shares and "%" not in cell.text:
                rate *= 100
            return rate if rate is not None and is_rate(rate) else None
        if isinstance(cell.value, Decimal):
            return cell.value
        mark = mark_in(self.currency.value, self._list.mark)
        if held == "item_quantity":
            return parse_quantity(cell.text, mark)
        value, doubt = read_amount(cell.text, mark, self._list.is_currency)
        return None if doubt else value

    def number(self, held: str) -> Decimal | None:
        return self._added_up(held, self._entry.cells.get(held, ()))

    def _added_up(self, held: str, cells: Sequence[Cell]) -> Decimal | None:
        """What stands side by side, such as the rates of several taxes. None if there is
        nothing, or something that can't be read."""
        numbers = [self._number(held, cell) for cell in cells]
        known = [number for number in numbers if number is not None]
        return sum(known, Decimal(0)) if known and len(known) == len(numbers) else None

    def amount(self, name: str) -> Extracted[Decimal]:
        """An amount of the whole invoice, or the sum if only its lines have one."""
        held, of_lines = _AMOUNTS[name]
        if cells := self._entry.cells.get(held):
            return self._sum(held, cells, f"Sum of {len(cells)} columns.")
        if held in self._list.columns or of_lines not in self._list.columns:
            return self._missing(Extracted[Decimal], held)
        lines = [(row, line.get(of_lines, [])) for row, line in self._entry.lines]
        filled = [cells for _, cells in lines if cells]
        gaps = [row for row, cells in lines if not cells]
        if not filled or (gaps and name != "tax"):  # which is left out where there is none
            return self._missing(Extracted[Decimal], of_lines, next(iter(gaps), None))
        cells = [cell for cells in filled for cell in cells]
        return self._sum(of_lines, cells, f"Sum of {len(filled)} rows.")

    def _sum(self, held: str, cells: Sequence[Cell], note: str) -> Extracted[Decimal]:
        numbers = [self._number(held, cell) for cell in cells]
        known = [number for number in numbers if number is not None]
        if len(known) < len(cells):
            return self._found(Extracted[Decimal], cells[numbers.index(None)], None)
        if len(cells) == 1:
            return self._found(Extracted[Decimal], cells[0], known[0])
        shown = [cell.text for cell in cells[:3]] + ["…"] * (len(cells) > 3)
        found = self._found(Extracted[Decimal], cells[0], sum(known, Decimal(0)), " + ".join(shown))
        found.note = found.note or note
        return found

    def discount_of(self, invoice: Invoice, rate: Decimal) -> Extracted[Decimal]:
        """What a discount in percent comes to, if that is what leads to the total."""
        cell, subtotal, total = (
            self._cell("discount_rate"),
            invoice.subtotal.value,
            invoice.total.value,
        )
        if cell and subtotal is not None and total is not None:
            unit = minor_unit(invoice.currency.value)
            amount = (subtotal * rate / 100).quantize(unit)
            rest = subtotal - amount + (invoice.tax.value or 0) + (invoice.shipping.value or 0)
            if amount and abs(rest - total) <= unit:
                found = self._found(Extracted[Decimal], cell, amount)
                found.note = found.note or f"{rate.normalize():f}% of {subtotal:,}."
                return found
        return invoice.discount

    def other_totals(self) -> Iterable[Extracted[Decimal]]:
        """What the other rows of an invoice say that it comes to."""
        for cell in self._entry.other_totals:
            yield self._found(Extracted[Decimal], cell, self._number("total", cell))

    # --- Line items ---

    def line(self, row: int, cells: _Cells) -> LineItem:
        item = LineItem()
        doubts: list[str] = []

        def fill(name: str, filled: Sequence[Cell], value: object) -> None:
            setattr(item, name, value)
            unsure = [self._list.doubts.get(column_of(cell.address)) for cell in filled]
            if value is None:
                item.status[name] = FieldStatus.INVALID
            elif any(unsure):
                item.status[name] = FieldStatus.UNCERTAIN
                doubts.extend(filter(None, unsure))

        if text := cells.get("item_description"):
            fill("description", text, text[0].text)
        for name, columns in _NUMBERS.items():
            held = next((held for held in columns if held in cells), None)
            if held:
                value = self._added_up(held, cells[held])
                fill(name, cells[held], abs(value) if value and name == "discount" else value)
        in_order = sorted((one for some in cells.values() for one in some), key=_place)
        shown = "  ".join(cell.text for cell in in_order)
        item.evidence = self._evidence(in_order[0].address, shown)
        item.note = next(iter(doubts), None)
        return item


def _place(cell: Cell) -> int:
    return column_of(cell.address)
