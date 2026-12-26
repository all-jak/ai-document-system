"""Turning printed text into typed values, with the whole document as context.

The AI model says what a date or the sign of a currency means. The print has to allow it, and a
person is asked where it allows more than that.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from functools import cached_property
from itertools import chain

from docintel.domain.amounts import (
    apart,
    are_shares,
    decimal_mark,
    is_money,
    parse_amount,
    parse_rate,
    parse_with_one_mark,
)
from docintel.domain.currency import CURRENCY_CODES, mark_in, meanings
from docintel.domain.dates import (
    Order,
    ParsedDate,
    date_order,
    find_dates,
    is_printed,
    parse_date,
)
from docintel.domain.invoice import (
    AMOUNT_FIELDS,
    LINE_COLUMNS,
    LINE_RATES,
    Evidence,
    Extracted,
    FieldStatus,
    Invoice,
    LineItem,
    TaxLine,
)
from docintel.domain.sums import proven_amounts
from docintel.domain.validation import listing, plain_amount
from docintel.extraction.readings import RawInvoice, RawLine, RawTax, Reading
from docintel.pipeline.layout import Box, Page

INFERRED = 0.85
"""Confidence in a value that the print alone leaves open."""
UNCLEAR = 0.5

_NUMBER_WITH_UNIT = re.compile(
    r"^[x×@]? ?(-?\d(?:[\d.,']| (?=\d))*) ?(?:[x×]|[^\W\d_][^\d%]*(?:(?<=m)[23])?)?$",
    re.IGNORECASE,
)


class Context:
    """What the rest of the document says about how to read one value."""

    def __init__(self, raw: RawInvoice, pages: Sequence[Page]) -> None:
        self._raw = raw
        self._pages = {page.number: page for page in pages}

    @cached_property
    def currency(self) -> Extracted[str]:
        return read_currency(self._raw.currency, self._raw.currency_code)

    @cached_property
    def amounts(self) -> dict[str, list[Reading]]:
        """What is printed for each amount of the invoice."""
        raw = self._raw
        printed = {
            "subtotal": [raw.subtotal],
            "discount": [raw.discount],
            "shipping": raw.charges,
            "tax": [tax.amount for tax in raw.taxes],
            "total": [raw.total],
        }
        return {name: [one for one in found if one] for name, found in printed.items()}

    @cached_property
    def mark(self) -> str | None:
        """Other numbers on the page say nothing about it: 14.35 may be a time."""
        money = [*chain.from_iterable(self.amounts.values())]
        for line in self._raw.lines:
            money += filter(None, [line.unit_price, line.discount, *line.tax, line.amount])
        quantities = [line.quantity.text for line in self._raw.lines if line.quantity]
        learned = decimal_mark(one.text for one in money) or decimal_mark(quantities)
        return mark_in(self.currency.value, learned)

    def is_currency(self, words: str) -> bool:
        """Whether it is the name of a currency, or what this document has for its own."""
        own = self._raw.currency.text if self._raw.currency else ""
        return bool(meanings(words)) or _bare(words) == _bare(own)

    @cached_property
    def shares(self) -> list[str]:
        """The columns of percentages that a spreadsheet stores as shares."""
        lines = [_printed(line) for line in self._raw.lines]
        cells = {
            name: [cell for line in lines for cell in line.get(name, ())] for name in LINE_RATES
        }
        return [name for name, column in cells.items() if _are_shares(column)]

    @cached_property
    def order(self) -> Order | None:
        """How the other dates of the document are written."""
        rows = (row for page in self._pages.values() for row in page.rows())
        texts = (segment.text for row in rows for segment in row.segments)
        return date_order(found for text in texts for found in find_dates(text))

    def is_unclear(self, reading: Reading) -> bool:
        page = self._pages.get(reading.page)
        return page is not None and not page.is_legible(reading.legibility)


def interpret(raw: RawInvoice, pages: Sequence[Page]) -> Invoice:
    """Type every reading. Nothing is dropped silently: a value that can't be read
    keeps its printed text as evidence and a status that says what is wrong."""
    context = Context(raw, pages)
    taxes = [_amount(tax.amount, context) for tax in raw.taxes]
    invoice = Invoice(
        document_type=raw.document_type,
        looks_like=raw.looks_like,
        other_documents=list(raw.other_documents),
        invoice_number=_text(raw.invoice_number, context),
        invoice_date=_date(raw, context),
        supplier_name=_text(raw.supplier_name, context),
        customer_name=_text(raw.customer_name, context),
        currency=context.currency,
        subtotal=_amount(raw.subtotal, context),
        discount=_amount(raw.discount, context),
        shipping=_sum([_amount(charge, context) for charge in raw.charges], "charges"),
        tax=_sum(taxes, "tax lines"),
        tax_lines=[
            _tax_line(tax, amount, context) for tax, amount in zip(raw.taxes, taxes, strict=True)
        ],
        total=_amount(raw.total, context),
        line_items=[_line(line, context) for line in raw.lines],
    )
    if invoice.discount.value is not None:
        invoice.discount.value = abs(invoice.discount.value)
    _settle_amounts(invoice, raw.lines, context)
    for name, suggestion in raw.rejected.items():
        kind = type(getattr(invoice, name))
        setattr(invoice, name, kind(status=FieldStatus.REJECTED, note=suggestion))
    return invoice


def _settle_amounts(invoice: Invoice, lines: Sequence[RawLine], context: Context) -> None:
    """An amount that fits a sum was read right, however faint it is. Others stay in doubt, and so
    does what the model isn't sure of: it may have made it fit."""
    proven = proven_amounts(invoice)
    for name in AMOUNT_FIELDS:
        field: Extracted[Decimal] = getattr(invoice, name)
        if field.status is not FieldStatus.UNCERTAIN:
            continue
        if name in proven and not _reason(context.amounts[name]):
            field.status = FieldStatus.FOUND
        else:
            field.confidence = min(field.confidence, UNCLEAR)
    for index, (item, line) in enumerate(zip(invoice.line_items, lines, strict=True)):
        for column, readings in _printed(line).items():
            if f"line_items.{index}.{column}" in proven and not (line.doubt or _reason(readings)):
                item.status.pop(column, None)


# --- Single values -----------------------------------------------------------------


def _evidence(reading: Reading) -> Evidence:
    return Evidence(page=reading.page, quote=reading.text, box=reading.box, cell=reading.cell)


def _reason(readings: Iterable[Reading]) -> str | None:
    """Why the model isn't sure of them, if it isn't."""
    return next((reading.doubt for reading in readings if reading.doubt), None)


def _doubt(field: Extracted, note: str | None) -> None:
    field.status = FieldStatus.UNCERTAIN
    field.confidence = min(field.confidence, UNCLEAR)
    field.note = note


def _text(reading: Reading | None, context: Context) -> Extracted[str]:
    value = " ".join(reading.text.split()).strip(" ,;:|") if reading else ""
    if reading is None or not value:
        return Extracted[str].missing()
    found = Extracted[str](
        value=value,
        status=FieldStatus.FOUND,
        confidence=reading.confidence,
        evidence=_evidence(reading),
    )
    if reading.doubt or context.is_unclear(reading):
        _doubt(found, reading.doubt)
    return found


def _bare(sign: str) -> str:
    return sign.strip(" .:()").casefold()


def read_currency(reading: Reading | None, code: str | None) -> Extracted[str]:
    """The currency that a printed sign stands for. If there are several, the model's word counts.
    For a word that is not known for a currency it counts too, but a person has to check it."""
    if reading is None:
        return Extracted[str].missing()
    found = Extracted[str](
        status=FieldStatus.FOUND, confidence=reading.confidence, evidence=_evidence(reading)
    )
    possible = meanings(reading.text)
    if code is None and len(possible) == 1:
        [code] = possible
    note = f"“{reading.text}” was read as {code}."
    if code in possible:
        found.value = code
        if len(possible) != 1:
            found.confidence, found.note = min(found.confidence, INFERRED), note
        if reading.doubt:
            _doubt(found, reading.doubt)
    elif not possible and code in CURRENCY_CODES and any(map(str.isalpha, reading.text)):
        found.value = code
        _doubt(found, reading.doubt or f"{note} Please check it.")
    elif len(possible) == 1:
        [found.value] = possible
        _doubt(found, f"“{reading.text}” is printed, but {code} was suggested.")
    else:
        _doubt(found, f"“{reading.text}” could not be matched with a currency.")
    return found


def _date(raw: RawInvoice, context: Context) -> Extracted[date]:
    """If day and month could be swapped, another date in the document tells which comes first, or
    else the country of the supplier. How the model converts the date itself is no evidence: it
    often knows that the month comes first there, and then writes the day as if it didn't."""
    reading, iso = raw.invoice_date, raw.iso_date
    if reading is None or not (iso or len(re.findall(r"\d+", reading.text)) > 1):
        return Extracted[date].missing()  # "INV-77" is no date that was printed wrongly
    found = Extracted[date](
        status=FieldStatus.FOUND, confidence=reading.confidence, evidence=_evidence(reading)
    )
    order = context.order or raw.date_order
    either, possible = _days(parse_date(reading.text)), _days(parse_date(reading.text, order))
    found.value = next(iter(possible), None)
    if iso and not (order and iso in either):
        found.value = iso
    if found.value is None:
        found.status = FieldStatus.INVALID
        return found
    others = [day for day in possible if day != found.value]
    note = read_as(reading.text, found.value)
    if others:
        _doubt(found, either_day(found.value, others[0]))
    elif not possible and not is_printed(found.value, reading.text):
        _doubt(found, f"{note} Please check it.")
    elif not possible or (either != [found.value] and not context.order):
        found.confidence, found.note = min(found.confidence, INFERRED), note
    if reading.doubt or context.is_unclear(reading):
        _doubt(found, reading.doubt or found.note)
    return found


def _days(printed: ParsedDate | None) -> list[date]:
    return [day for day in (printed.value, printed.alternative) if day] if printed else []


def _in_words(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def read_as(text: str, day: date) -> str:
    return f"“{text}” was read as {_in_words(day)}."


def either_day(one: date, other: date) -> str:
    return f"Could be {_in_words(one)} or {_in_words(other)}."


def read_amount(
    text: str, mark: str | None, is_currency: Callable[[str], bool]
) -> tuple[Decimal | None, str | None]:
    """An amount and, if more than a currency stands beside it or a mark is wrong, what to tell
    about that."""
    amount, words = apart(text)
    value = parse_amount(amount, mark)
    if value is not None and (not words or is_currency(words)):
        return value, None
    if value is None:
        value = parse_with_one_mark(amount)
    if value is None or not is_money(amount):  # as in "see note 3"
        return None, None
    return value, f"“{text}” was read as {plain_amount(value)}. Please check it."


def _amount(
    reading: Reading | None,
    context: Context,
    parse: Callable[[str, str | None], Decimal | None] | None = None,
) -> Extracted[Decimal]:
    """One in unclear print is only marked: its neighbours may still prove it."""
    if reading is None:
        return Extracted[Decimal].missing()
    value, note = (
        (parse(reading.text, context.mark), None)
        if parse
        else read_amount(reading.text, context.mark, context.is_currency)
    )
    is_unclear = note or context.is_unclear(reading)
    found = Extracted[Decimal](
        value=value,
        status=FieldStatus.UNCERTAIN if is_unclear else FieldStatus.FOUND,
        confidence=reading.confidence,
        evidence=_evidence(reading),
        note=note,
    )
    if found.value is None:
        found.status = FieldStatus.INVALID
    elif reading.doubt:
        _doubt(found, reading.doubt)
    return found


def _sum(parts: list[Extracted[Decimal]], called: str) -> Extracted[Decimal]:
    if len(parts) < 2:
        return parts[0] if parts else Extracted[Decimal].missing()
    unread = next((part for part in parts if part.value is None), None)
    if unread:
        return unread
    evidence = [part.evidence for part in parts if part.evidence]
    same_page = {item.page for item in evidence} == {evidence[0].page}
    uncertain = [part for part in parts if part.status is FieldStatus.UNCERTAIN]
    notes = [part.note for part in uncertain if part.note]
    return Extracted[Decimal](
        value=sum((part.value for part in parts if part.value is not None), Decimal(0)),
        status=FieldStatus.UNCERTAIN if uncertain else FieldStatus.FOUND,
        confidence=min(part.confidence for part in parts),
        evidence=Evidence(
            page=evidence[0].page,
            quote=" + ".join(item.quote for item in evidence),
            box=_around([item.box for item in evidence]) if same_page else evidence[0].box,
            cell=evidence[0].cell,
        ),
        note=next(iter(notes), None) if uncertain else f"Sum of {len(parts)} {called}.",
    )


def _around(boxes: Iterable[Box | None]) -> Box | None:
    known = [box for box in boxes if box]
    if not known:
        return None
    left, top, right, bottom = zip(*known, strict=True)
    return min(left), min(top), max(right), max(bottom)


def _tax_line(tax: RawTax, amount: Extracted[Decimal], context: Context) -> TaxLine:
    """An unclear rate is left out, or somebody is asked to compare the tax with a wrong one."""
    rate = None
    if tax.rate and not tax.rate.doubt and not context.is_unclear(tax.rate):
        rate = parse_rate(tax.rate.text)
        if rate is not None and _are_shares([tax.rate]):
            rate *= 100
    return TaxLine(rate=rate, amount=amount.value, included=tax.included)


# --- Line items --------------------------------------------------------------------


def parse_quantity(text: str, mark: str | None) -> Decimal | None:
    """A number that may have a unit, as in "2 pcs" and "10 m2"."""
    plain = parse_amount(text, mark)
    match = _NUMBER_WITH_UNIT.match(" ".join(text.split())) if plain is None else None
    return parse_amount(match[1], mark) if match else plain


def _rate(text: str, _: str | None) -> Decimal | None:
    return parse_rate(text)


def _less(text: str, _: str | None) -> Decimal | None:
    """The rate of a discount. That it is taken off may be shown by a minus."""
    return parse_rate(text.strip("-\u2212\u2013 "))


_PARSERS = {"quantity": parse_quantity, "tax_rate": _rate, "discount_rate": _less}


def _are_shares(rates: Sequence[Reading]) -> bool:
    """Whether a spreadsheet stores these percentages as shares: 20 % as 0.2."""
    is_stored = all(rate.cell and "%" not in rate.text for rate in rates)
    return is_stored and are_shares(parse_rate(rate.text) for rate in rates)


def _printed(line: RawLine) -> dict[str, tuple[Reading, ...]]:
    """What stands in the columns of a line, as far as they are filled."""
    filled: dict[str, tuple[Reading, ...]] = {}
    for column in LINE_COLUMNS:
        cell = getattr(line, column)
        if cell:
            filled[column] = cell if isinstance(cell, tuple) else (cell,)
    if line.discount and "%" in line.discount.text:
        filled["discount_rate"] = filled.pop("discount")
    return filled


def _line(line: RawLine, context: Context) -> LineItem:
    readings = _printed(line)
    present = [reading for column in LINE_COLUMNS for reading in readings.get(column, ())]
    evidence = None
    if present:
        evidence = Evidence(
            page=present[0].page,
            quote=" ".join(reading.text for reading in present),
            box=_around(reading.box for reading in present if reading.page == present[0].page),
            cell=present[0].cell,
        )
    found: dict[str, Extracted] = {
        column: _text(parts[0], context)
        if column == "description"
        else _sum([_amount(part, context, _PARSERS.get(column)) for part in parts], "taxes")
        for column, parts in readings.items()
    }
    for column, cell in found.items():
        if isinstance(cell.value, Decimal) and column in context.shares:
            cell.value *= 100
        elif isinstance(cell.value, Decimal) and column == "discount":
            cell.value = abs(cell.value)
    status = {
        column: value.status
        for column, value in found.items()
        if value.status in (FieldStatus.UNCERTAIN, FieldStatus.INVALID)
    }
    if line.doubt:
        status = dict.fromkeys(found, FieldStatus.UNCERTAIN) | status
    for column in line.rejected:
        status[column] = FieldStatus.UNCERTAIN if column in found else FieldStatus.REJECTED
    unclear = (cell.note for cell in found.values() if cell.status is FieldStatus.UNCERTAIN)
    reason = line.doubt or _reason(present) or next(filter(None, unclear), None)
    notes = [reason, _withheld(line.rejected)]
    return LineItem(
        **{column: value.value for column, value in found.items()},
        evidence=evidence,
        status=status,
        note=" ".join(note for note in notes if note) or None,
    )


def _withheld(rejected: Mapping[str, str]) -> str | None:
    """What to tell a person about values that the model gave, but that are not printed there."""
    quotes = [f"“{text[:59]}…”" if len(text) > 60 else f"“{text}”" for text in rejected.values()]
    if len(quotes) == 1:
        [column] = rejected
        label = column.replace("_", " ")
        return f"{quotes[0]} was suggested as the {label}, but it is not printed there."
    return f"{listing(quotes)} were suggested, but they are not printed there." if quotes else None
