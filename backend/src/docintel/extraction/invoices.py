"""Reading one document with the AI model, and checking its answer against the pages.

The model copies printed texts and says what they are. The code looks every one of them up on
the page. That is also the answer to documents that try to talk to the model: what they make it
say still has to be printed where it says so.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import replace
from datetime import date
from functools import partial
from itertools import chain
from typing import Any

import cv2
import numpy as np
from pydantic import BaseModel

from docintel.domain.dates import order_in
from docintel.domain.identity import is_in_address
from docintel.domain.invoice import DocumentType, Lookalike
from docintel.extraction.ai import Assistant, Picture, Task, in_short, prompt
from docintel.extraction.answers import InvoiceAnswer, Printed, PrintedItem, PrintedTax
from docintel.extraction.at_once import at_once
from docintel.extraction.errors import AiError
from docintel.extraction.grounding import Grounder
from docintel.extraction.placing import Place, place_items
from docintel.extraction.readings import RawInvoice, RawLine, RawTax, Reading
from docintel.pipeline.layout import Box, Page

READ = Task("invoice", prompt("invoice"), InvoiceAnswer)

LINES_AT_ONCE = 100
"""Longer documents are read in parts. An answer about more could outgrow what a model can write,
or take it too long."""
PICTURES_AT_ONCE = 5
"""Some providers take no more in one request."""
PICTURE_SIDE = 1568
"""Pixels. Most providers scale larger pictures down."""
_MAY_BE_PICTURES = ("rejected", "too_long", "unknown_model")
"""How providers refuse pictures if a model takes none. OpenRouter finds no model that would."""
_MOST_COMPLAINTS = 10

type PageImage = Callable[[int], np.ndarray]
"""Gives the upright picture of a page. Raises ``LookupError`` if there is none."""

_NAMES = ("invoice_number", "invoice_date", "supplier_name", "customer_name", "currency")
_WITH = {"invoice_date": ("date_order", "iso_date"), "currency": ("currency_code",)}
_AMOUNTS = ("subtotal", "discount", "total")
_LISTS = {"taxes": "tax", "charges": "shipping"}
"""Values that may be printed several times, and the field they are added up in."""
_LOOKALIKES: dict[str, Lookalike] = {like.value: like for like in Lookalike}
_SEVERAL = ("tax_rate", "tax")
"""Columns of a line item that may hold more than one value."""
_MONEY = ("unit_price", "discount", "tax", "amount")
_RATES = ("discount_rate", "tax_rate")
_DOMAIN = re.compile(r"(?:@|https?://(?:www\.)?|\bwww\.)((?:[\w-]+\.)+[^\W\d_]{2,})", re.I)
"""The domain of an e-mail address or a website."""


class PartAnswer(BaseModel):
    """What a model said about one part of a long document."""

    pages: list[int]
    model: str
    has_pictures: bool
    """Whether it saw the scanned pages, or only the text that was recognised on them."""
    answer: InvoiceAnswer


def read_invoice(
    assistant: Assistant,
    pages: Sequence[Page],
    image: PageImage | None = None,
    *,
    known: Iterable[PartAnswer] = (),
    keep: Callable[[PartAnswer], None] | None = None,
) -> RawInvoice:
    """What is printed on the pages of one document.

    A long one is read in parts. ``keep`` is given every answer about one of them as soon as it
    is there, and may be called from several threads. If something goes wrong with another part,
    these answers are ``known`` the next time and don't have to be paid for again.
    """
    parts = list(_parts(pages))
    if len(parts) == 1:
        grounder = Grounder(pages)
        raw = _look_up(grounder, _ask_about(assistant, grounder, pages, image))
        return _check_who_is_who(raw, pages)
    earlier = {tuple(part.pages): part for part in known if part.model == assistant.name}

    def read(index: int) -> RawInvoice:
        part, grounder = parts[index], Grounder(parts[index])
        answered = earlier.get(tuple(page.number for page in part))
        if answered is None:
            where = f"This is part {index + 1} of {len(parts)} of one long document.\n"
            answered = _ask_about(assistant, grounder, part, image, where)
            if keep:
                keep(answered)
        return _look_up(grounder, answered)

    found: dict[int, RawInvoice] = {}
    questions = ((index, partial(read, index)) for index in range(len(parts)))
    # All parts are needed. If one can't be read, the others would be asked about in vain.
    for results in at_once(questions, assistant.at_once, ends=lambda _: True):
        found |= {index: raw for index, raw in results if isinstance(raw, RawInvoice)}
    return _check_who_is_who(_join([found[index] for index in range(len(parts))]), pages)


def _check_who_is_who(raw: RawInvoice, pages: Sequence[Page]) -> RawInvoice:
    """Doubt both names if the e-mail and web addresses on the pages carry the customer's name
    and none of them the supplier's: a business prints its own, so they may be swapped."""
    supplier, customer = raw.supplier_name, raw.customer_name
    if supplier is None or customer is None:
        return raw
    words = (word.text for page in pages for word in page.words)
    domains = [domain.lower() for word in words for domain in _DOMAIN.findall(word)]
    theirs = next((domain for domain in domains if is_in_address(customer.text, domain)), None)
    if theirs is None or any(is_in_address(supplier.text, domain) for domain in domains):
        return raw
    doubt = in_short(
        f"“{theirs}” carries the customer’s name, and no address here carries the supplier’s. "
        "Check that the two are not the wrong way round."
    )
    raw.supplier_name = replace(supplier, doubt=supplier.doubt or doubt)
    raw.customer_name = replace(customer, doubt=customer.doubt or doubt)
    return raw


def _parts(pages: Sequence[Page]) -> Iterator[list[Page]]:
    part: list[Page] = []
    for page in pages:
        lines = sum(len(one.rows()) for one in (*part, page))
        scans = sum(one.is_scanned for one in (*part, page))
        if part and (lines > LINES_AT_ONCE or scans > PICTURES_AT_ONCE):
            yield part
            part = []
        part.append(page)
    yield part


def _pictures(pages: Sequence[Page], image: PageImage | None) -> Iterator[Picture]:
    for page in pages:
        if image is None or not page.is_scanned:
            continue
        try:
            yield Picture(f"Picture of page {page.number}:", _jpeg(image(page.number)))
        except LookupError:
            continue


def _jpeg(picture: np.ndarray) -> bytes:
    scale = PICTURE_SIDE / max(picture.shape[:2])
    if scale < 1:
        picture = cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


def _ask_about(
    assistant: Assistant,
    grounder: Grounder,
    pages: Sequence[Page],
    image: PageImage | None,
    where: str = "",
) -> PartAnswer:
    text = f"{where}<document>\n{grounder.listing}\n</document>"

    def ask(*pictures: Picture) -> PartAnswer:
        checked = _Checked(grounder, has_pictures=bool(pictures))
        return PartAnswer(
            pages=[page.number for page in pages],
            model=assistant.name,
            has_pictures=bool(pictures),
            answer=assistant.ask(READ, text, pictures, checked.complain),
        )

    pictures = list(_pictures(pages, image))
    try:
        return ask(*pictures)
    except AiError as error:
        if not pictures or error.code not in _MAY_BE_PICTURES:
            raise
    # The recognised text says most of it.
    return ask()


def _look_up(grounder: Grounder, part: PartAnswer) -> RawInvoice:
    return _Checked(grounder, has_pictures=part.has_pictures).read(part.answer)


# --- Checking the answer -----------------------------------------------------------


class _Checked:
    """Finds the values of an answer on the pages, and collects what is not there."""

    def __init__(self, grounder: Grounder, *, has_pictures: bool) -> None:
        self._grounder = grounder
        self._has_pictures = has_pictures
        self._has_complained = False
        self._missing: list[str] = []

    def complain(self, answer: InvoiceAnswer) -> str | None:
        """Tells the model once what is not printed. It often is, but was not copied exactly."""
        self.read(answer)
        if self._has_complained or not self._missing:
            return None
        self._has_complained = True
        return "\n".join(
            [
                "These values are not printed on the lines that you named:",
                *(f"- {missing}" for missing in self._missing[:_MOST_COMPLAINTS]),
                "Give the whole answer again. Copy each value exactly as it is printed, or leave "
                "it out if it is not there.",
            ]
        )

    def read(self, answer: InvoiceAnswer) -> RawInvoice:
        """Keep what is printed in the document, and note what is not."""
        self._missing = []
        looks_like = _LOOKALIKES.get(answer.document_type)
        raw = RawInvoice(document_type=_type_of(answer.document_type), looks_like=looks_like)
        raw.other_documents = tuple(filter(None, map(in_short, answer.other_documents)))
        for name in (*_NAMES, *_AMOUNTS):
            value: Printed | None = getattr(answer, name)
            if value is None or not value.text.strip():
                continue
            found = self._find(name, value, whole=name == "invoice_number", amount=name in _AMOUNTS)
            if found:
                setattr(raw, name, found)
            else:
                raw.rejected[name] = in_short(value.text)
        if answer.invoice_date:
            raw.date_order = order_in(answer.invoice_date.country)
            raw.iso_date = _day(answer.invoice_date.iso)
        if raw.invoice_date and not raw.invoice_date.doubt:
            raw.invoice_date = replace(raw.invoice_date, doubt=_may_be_another(answer))
        if answer.currency:
            raw.currency_code = answer.currency.code.strip().upper() or None
        raw.charges = tuple(found for _, found in self._each(raw, "charges", answer.charges))
        raw.taxes = tuple(self._tax(*tax) for tax in self._each(raw, "taxes", answer.taxes))
        raw.lines = list(self._lines(answer))
        return raw

    def _find(
        self, name: str, value: Printed, *, whole: bool = False, amount: bool = False
    ) -> Reading | None:
        found = self._grounder.find(value.text, value.line, whole=whole, amount=amount)
        found = found or self._seen(value.text, value.line)
        if found is None:
            self._missing.append(f"“{value.text}” ({name}, line {value.line})")
            return None
        return replace(found, doubt=in_short(value.doubt or "") or found.doubt)

    def _seen(self, text: str, line: int) -> Reading | None:
        return self._grounder.seen(text, line) if self._has_pictures else None

    def _each[T: Printed](
        self, raw: RawInvoice, name: str, values: Iterable[T]
    ) -> Iterator[tuple[T, Reading]]:
        for value in values:
            if not value.text.strip():
                continue
            if found := self._find(name, value, amount=True):
                yield value, found
            else:
                raw.rejected[_LISTS[name]] = in_short(value.text)

    def _tax(self, tax: PrintedTax, amount: Reading) -> RawTax:
        nearby = self._grounder.around(tax.line, by=2)
        rate = self._grounder.find(tax.rate, tax.line, among=nearby) if tax.rate else None
        if tax.rate and (rate is None or rate.doubt):
            own = self._grounder.around(tax.line, by=0)
            rate = self._grounder.rate(tax.rate, own, [amount.box]) or rate
        return RawTax(amount=amount, rate=rate, included=tax.included)

    def _lines(self, answer: InvoiceAnswer) -> Iterator[RawLine]:
        items = [(item, cells) for item in answer.line_items if (cells := _cells(item))]
        texts = [list(chain.from_iterable(cells.values())) for _, cells in items]
        totals = (answer.subtotal, answer.discount, *answer.charges, *answer.taxes, answer.total)
        places = place_items(
            named=[item.line for item, _ in items],
            others=[value.line for value in totals if value],
            last=len(self._grounder),
            count=lambda index, line: self._grounder.count(texts[index], line),
        )
        for (item, cells), place in zip(items, places, strict=True):
            yield self._line(item, cells, place)

    def _line(self, item: PrintedItem, cells: dict[str, list[str]], place: Place) -> RawLine:
        """What is not printed there is kept apart: a person has to know that it is missing."""
        found: dict[str, Any] = {}
        rejected: dict[str, str] = {}
        taken: list[Box | None] = []
        # Rates come last. By then it is known which numbers are something else.
        for column, texts in sorted(cells.items(), key=lambda cell: cell[0] in _RATES):
            among = place.description if column == "description" else place.numbers
            line = among[0] if among else item.line
            readings = []
            for text in texts:
                reading = self._grounder.find(
                    text,
                    line,
                    numeric=column == "quantity",
                    amount=column in _MONEY,
                    among=among,
                )
                if column in _RATES and (reading is None or reading.doubt):
                    reading = self._grounder.rate(text, among, taken) or reading
                reading = reading or self._seen(text, line)
                if reading:
                    readings.append(reading)
                    taken.append(reading.box)
                else:
                    self._missing.append(f"“{text}” ({column} of a line item, line {item.line})")
                    rejected[column] = " + ".join(filter(None, [rejected.get(column), text]))
            if readings:
                found[column] = tuple(readings) if column in _SEVERAL else readings[0]
        return RawLine(**found, doubt=in_short(item.doubt or "") or None, rejected=rejected)


def _cells(item: PrintedItem) -> dict[str, list[str]]:
    """What the answer gives for a line item, by column."""
    given = {
        "description": [item.description],
        "quantity": [item.quantity],
        "unit_price": [item.unit_price],
        "discount": [item.discount],
        "discount_rate": [item.discount_rate],
        "tax_rate": item.tax_rates,
        "tax": item.taxes,
        "amount": [item.amount],
    }
    filled = {
        name: [text for text in texts if text and text.strip()] for name, texts in given.items()
    }
    return {name: texts for name, texts in filled.items() if texts}


def _type_of(answer: str) -> DocumentType:
    if answer == Lookalike.CORRECTION:
        return DocumentType.CREDIT_NOTE
    return DocumentType.INVOICE if answer in _LOOKALIKES else DocumentType(answer)


def _may_be_another(answer: InvoiceAnswer) -> str | None:
    """A date that the page doesn't call the invoice date, but that the answer has as another."""
    day = answer.invoice_date
    if day is None or day.label:
        return None
    for other in answer.other_dates:
        if other.text.strip() == day.text.strip():
            name = f" (“{other.label}”)" if other.label else ""
            return in_short(f"“{day.text}” may be another date{name}.")
    return None


def _day(iso: str | None) -> date | None:
    try:
        return date.fromisoformat(iso or "")
    except ValueError:
        return None


# --- Long documents ----------------------------------------------------------------


def _join(parts: Sequence[RawInvoice]) -> RawInvoice:
    """Names come from the first part that has them, totals from the last."""
    whole = next((part for part in parts if part.looks_like is not Lookalike.OTHER), parts[0])
    joined = RawInvoice(document_type=whole.document_type, looks_like=whole.looks_like)
    for part in parts:
        for name in _NAMES:
            if getattr(joined, name) is None:
                for of in (name, *_WITH.get(name, ())):
                    setattr(joined, of, getattr(part, of))
        for name in (*_AMOUNTS, *_LISTS):
            setattr(joined, name, getattr(part, name) or getattr(joined, name))
        joined.lines += part.lines
        joined.other_documents += part.other_documents
        joined.rejected |= part.rejected
    joined.other_documents = tuple(dict.fromkeys(joined.other_documents))
    for name in (*_NAMES, *_AMOUNTS, *_LISTS):
        if getattr(joined, name):
            joined.rejected.pop(_LISTS.get(name, name), None)
    return joined
