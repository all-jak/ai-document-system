"""Six invoice layouts from continental Europe, each in the language of its country:

- a letter from a German craftsman, with the number in its heading and the date beside the town
- a Swiss invoice that ends with the official payment slip and its QR code
- a French one from a widespread free program, with sender and recipient in two boxes and
  the totals at the foot of the page
- the readable copy of an Italian electronic invoice, with the official names of its fields
- the letter paper of a small Dutch company, which stands in a column on the right
- a Portuguese one from a bookkeeping program that prints all its totals, also those of 0,00

All values are printed as the spec gives them, and what the spec leaves out stays off the
page. Bank details, registrations, orders and the like are made up for each supplier.
"""

from __future__ import annotations

import random
import unicodedata
import zlib
from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit

from evaluation.drawing import Layout, Locale, Pen, printable
from evaluation.invoices import CENT, InvoiceSpec, Item, Party

Colour = tuple[float, float, float]
Column = tuple[float, str, bool]
"""Its place, its heading, and whether it ends there instead of starting there."""

BLACK: Colour = (0, 0, 0)
WHITE: Colour = (1, 1, 1)
HARD_SPACE = "\u00a0"
UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})

# --- Helpers for drawing -----------------------------------------------------


def _pages(count: int, first: int, later: int, closing: int = 0) -> list[range]:
    """Which lines go on which page.

    ``first`` and ``later`` are how many fit on a page, and ``closing`` is how many of them
    have to make room for what comes after the table.
    """
    pages, start = [], 0
    while count - start > (room := later if pages else first) - closing:
        # At least one line goes on the last page.
        pages.append(range(start, min(start + room, count - 1)))
        start = pages[-1].stop
    return [*pages, range(start, count)]


def _ink(pen: Pen, colour: Colour = BLACK) -> None:
    """The colour of what is written from here on."""
    pen.canvas.setFillColorRGB(*colour)


def _box(
    pen: Pen,
    corners: tuple[float, float, float, float],
    fill: Colour | None = None,
    border: bool = False,
    radius: float = 0,
) -> None:
    """A rectangle from its upper left to its lower right corner, measured from the top."""
    x0, y0, x1, y1 = corners
    if fill:
        _ink(pen, fill)
    place = (x0, pen.height - y1, x1 - x0, y1 - y0)
    pen.canvas.roundRect(*place, radius, stroke=int(border), fill=int(fill is not None))
    _ink(pen)


def _upright(pen: Pen, x: float, y0: float, y1: float) -> None:
    pen.canvas.line(x, pen.height - y0, x, pen.height - y1)


def _fit(pen: Pen, x: float, y: float, text: str, width: float, **style) -> None:
    """One line of text, in smaller type if it is too long for its place."""
    size = style.pop("size", pen.body)
    font = pen.bold_font if style.get("bold") else pen.font
    needed = pen.canvas.stringWidth(printable(text), font, size) or 1
    pen.text(x, text, y=y, size=min(size, size * width / needed), **style)


def _centred(pen: Pen, x: float, y: float, text: str, size: float, bold: bool = False) -> None:
    pen.canvas.setFont(pen.bold_font if bold else pen.font, size)
    pen.canvas.drawCentredString(x, pen.height - y, printable(text))


def _stack(
    pen: Pen, x: float, y: float, lines: Iterable[str], leading: float, width: float = 0, **style
) -> float:
    """Lines of text below each other, none wider than ``width``. Returns the place of the next."""
    for line in lines:
        _fit(pen, x, y, line, width or pen.width, **style)
        y += leading
    return y


def _row(pen: Pen, columns: Sequence[Column], values: Sequence[str] = (), **style) -> None:
    """A row of a table. Without values it is the one with the headings."""
    for index, (x, heading, ends) in enumerate(columns):
        pen.text(x, values[index] if values else heading, right=ends, **style)


def _qr(pen: Pen, x: float, y: float, size: float, text: str) -> None:
    drawing = Drawing(size, size)
    drawing.add(QrCodeWidget(text, barWidth=size, barHeight=size, barBorder=0, barLevel="M"))
    renderPDF.draw(drawing, pen.canvas, x, pen.height - y - size)


# --- Helpers for what is written ---------------------------------------------


def _day(spec: InvoiceSpec, value: date) -> str:
    """A date with the month in words has no zero in front, as in 5. März 2026."""
    text = spec.day(value)
    return text.lstrip("0") if " " in text else text


def _when(spec: InvoiceSpec, days: int) -> str:
    """The date of an order or a delivery, counted from the day of the invoice."""
    start = spec.issued or spec.due - timedelta(days=30)
    return _day(spec, start + timedelta(days=days))


def _digits(source: random.Random, count: int) -> str:
    return str(source.randrange(10 ** (count - 1), 10**count))


def _grouped(text: str, size: int = 4) -> str:
    """In groups, as account numbers are printed."""
    return " ".join(text[start : start + size] for start in range(0, len(text), size))


def _comma(value: Decimal, places: int = 2) -> str:
    return f"{value:.{places}f}".replace(".", ",")


def _site(party: Party) -> str:
    """The first name of a company makes its address, as in vanmare.example for van Mare NV."""
    words = party.name.split()
    first = next((place for place, word in enumerate(words) if word[0].isupper()), 0)
    name = "".join(words[: first + 1]).casefold().translate(UMLAUTS)
    name = unicodedata.normalize("NFKD", name)
    return f"{''.join(char for char in name if char.isascii() and char.isalnum())}.example"


def _town(party: Party) -> str:
    """The place without its postcode."""
    return party.address[-1].split(" ", 1)[-1]


def _article(item: Item) -> str:
    """An article number, always the same one for the same article."""
    return f"{zlib.crc32(item.description.encode()) % 90000 + 10000}"


PIECE = {"DE": "Stck", "CH": "Stk.", "IT": "NR", "PT": "UN"}
UNITS = {  # for what isn't sold by the piece
    "Copier paper A4, 80 gsm": {"DE": "Pckg", "CH": "Pack", "IT": "CF", "PT": "EMB"},
    "Coffee beans, 1 kg": {"DE": "Pckg", "CH": "Pack", "IT": "CF", "PT": "EMB"},
    "Packing tape, 50 m": {"DE": "Rolle", "CH": "Rolle", "IT": "RT", "PT": "RL"},
    "Safety gloves, pair": {"DE": "Paar", "CH": "Paar", "IT": "PA", "PT": "PAR"},
    "Consulting services": {"DE": "Std", "CH": "Std.", "IT": "ORE", "PT": "H"},
    "Cloud hosting, monthly": {"DE": "Mon", "CH": "Mt.", "IT": "MESI", "PT": "MES"},
    "Annual software licence": {"DE": "Jahr", "CH": "Jahr", "IT": "ANNI", "PT": "ANO"},
    "Translation, per page": {"DE": "Seite", "CH": "Seite", "IT": "PAG", "PT": "PAG"},
}


def _unit(item: Item, country: str) -> str:
    return UNITS.get(item.description, PIECE)[country]


# --- German craftsman --------------------------------------------------------


GERMAN_MONTHS = (
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
)


def _handwerk(pen: Pen, spec: InvoiceSpec) -> None:
    """A letter with a sum carried from page to page."""
    extra = random.Random(spec.supplier.tax_id)
    supplier, register = spec.supplier, spec.supplier.tax_id[2:]
    left, right, accent = 62.0, pen.width - 48, (0.5, 0.11, 0.09)
    heading = f"Rechnung Nr. {spec.number}" if spec.number else "Rechnung"
    phone, account = f"030 23125-{_digits(extra, 2)}", _digits(extra, 5)
    offer = f"A-{_digits(extra, 5)} vom {_when(spec, -extra.randint(30, 50))}"
    begun, done = _when(spec, -extra.randint(9, 20)), _when(spec, -extra.randint(2, 6))
    project = extra.choice(
        ("Umbau Verwaltungsgebäude, 2. OG", "Modernisierung Bürotrakt", "Erweiterung Halle 3")
    )
    details = (
        ("Kunden-Nr.", spec.customer and account),
        ("Unser Angebot", offer),
        ("Ansprechpartner", extra.choice(("Herr Brandt", "Frau Seidel", "Herr Yilmaz"))),
        ("Durchwahl", phone),
    )
    feet = {  # place, and the room for each line
        (left, 126): (supplier.name, *supplier.address),
        (194, 106): (f"Telefon {phone}", f"Telefax {phone}9", f"info@{_site(supplier)}"),
        (306, 132): (
            extra.choice(("Volksbank eG", "Sparkasse", "Raiffeisenbank eG")),
            f"IBAN {_grouped(f'DE{_digits(extra, 20)}')}",
            f"BIC GENODEF1{_digits(extra, 3)}",
        ),
        (444, 103): (
            f"Steuer-Nr. {register[:3]}/{register[3:6]}/{_digits(extra, 5)}",
            f"USt-IdNr. DE{register}",
            f"Handwerksrolle Nr. {_digits(extra, 6)}",
        ),
    }
    columns = (
        (left, "Pos.", False),
        (134, "Menge", True),
        (141, "Einh.", False),
        (178, "Bezeichnung", False),
        (462, "EP in €", True),
        (right, "GP in €", True),
    )

    def lines_in_colour(*places: float) -> None:
        pen.canvas.setStrokeColorRGB(*accent)
        for y in places:
            pen.rule(left, right, y)
        pen.canvas.setStrokeGray(0)

    def letterhead() -> None:
        _ink(pen, accent)
        _centred(pen, pen.width / 2, 54, supplier.name, 21, bold=True)
        # A flash for a logo.
        flash = pen.canvas.beginPath()
        flash.moveTo(76, pen.height - 34)
        for x, y in ((64, 56), (73, 56), (67, 76), (86, 50), (76, 50), (80, 34)):
            flash.lineTo(x, pen.height - y)
        pen.canvas.drawPath(flash, stroke=0, fill=1)
        _ink(pen)
        trades = "Elektroinstallation · Netzwerktechnik · Kundendienst"
        _centred(pen, pen.width / 2, 70, f"Meisterbetrieb für {trades}", 10)
        lines_in_colour(84, 86)

    def letter() -> None:
        sender = " · ".join((supplier.name, *supplier.address))
        pen.text(left, sender, y=126, size=7)
        pen.rule(left, left + pen.canvas.stringWidth(printable(sender), pen.font, 7), 128.5)
        if spec.customer:
            lines = ("Firma", spec.customer.name, *spec.customer.address)
            _stack(pen, left, 146, lines, 13.5, size=11)
        y = 126.0
        for label, value in details:
            if value:
                pen.text(358, f"{label}:", y=y, size=9)
                _fit(pen, 434, y, value, right - 434, size=9)
                y += 12.5
        if spec.issued:
            place = f"{_town(supplier)}, den {_day(spec, spec.issued)}"
            pen.text(right, place, y=226, right=True)
        pen.text(left, heading, y=258, size=15, bold=True)
        pen.text(left, f"Bauvorhaben: {project}", y=277, bold=True)
        pen.text(left, f"Ausgeführt in der Zeit vom {begun} bis {done}", y=291)
        pen.text(left, "Sehr geehrte Damen und Herren,", y=316)
        pen.text(left, "für unsere Arbeiten und Lieferungen erlauben wir uns zu berechnen:", y=332)

    def carry(amount: Decimal) -> None:
        pen.text(178, "Übertrag")
        pen.text(right, spec.money(amount, symbol=False), right=True)
        pen.y += 17

    carried = Decimal(0)
    pages = _pages(len(spec.items), 22, 37, closing=10)
    for page, lines in enumerate(pages, 1):
        if page == 1:
            letterhead()
            letter()
            pen.y = 362.0
        else:
            pen.next_page()
            pen.text(left, f"Seite {page} zur {heading}")
            pen.text(right, supplier.name, right=True)
            pen.y = 92.0
        lines_in_colour(780)
        for (x, width), texts in feet.items():
            for row, text in enumerate(texts):
                _fit(pen, x, 791 + 9 * row, text, width, size=7.5)
        pen.rule(left, right, pen.y - 12)
        _row(pen, columns, bold=True)
        pen.rule(left, right, pen.y + 5)
        pen.y += 20
        if page > 1:
            carry(carried)
        for index in lines:
            item = spec.items[index]
            values = (
                str(index + 1),
                _comma(item.quantity, 3),
                _unit(item, "DE"),
                item.description,
                spec.money(item.unit_price, symbol=False),
                spec.money(item.amount, symbol=False),
            )
            _row(pen, columns, values)
            carried += item.amount
            pen.y += 17
        pen.rule(left, right, pen.y - 11)
        if page < len(pages):
            carry(carried)

    pen.y += 4
    for label, amount in (
        ("Nettosumme", spec.subtotal),
        (f"zzgl. {spec.tax_rate} % MwSt.", spec.tax),
    ):
        if amount is not None:
            pen.text(350, label)
            pen.text(right, spec.money(amount, symbol=False), right=True)
            pen.y += 16
    terms = [f"Zahlbar bis {_day(spec, spec.due)} ohne Abzug."]
    if spec.total is not None:
        pen.rule(350, right, pen.y - 11)
        pen.text(350, "Rechnungsbetrag", y=pen.y + 3, bold=True)
        pen.text(right, spec.money(spec.total), y=pen.y + 3, bold=True, right=True)
        pen.rule(350, right, pen.y + 8)
        pen.rule(350, right, pen.y + 10)
        pen.y += 19
        less = spec.money((spec.total * 2 / 100).quantize(CENT, ROUND_HALF_UP))
        terms.append(f"Bei Zahlung bis {_when(spec, 10)} gewähren wir 2 % Skonto ({less}).")
    if not spec.tax_rate:
        terms.insert(0, "Steuerschuldnerschaft des Leistungsempfängers nach § 13b UStG.")
    terms.append("Die Freistellungsbescheinigung nach § 48b EStG liegt Ihnen vor.")
    pen.y = _stack(pen, left, pen.y + 14, terms, 13.5)
    _stack(pen, left, pen.y + 10, ("Mit freundlichen Grüßen", "", supplier.name), 14)


# --- Swiss invoice with a payment slip ---------------------------------------


def _slip(pen: Pen, spec: InvoiceSpec, iban: str, reference: str) -> None:
    """Receipt and payment part. A standard fixes their words, sizes and places."""
    top, supplier, customer = pen.height - 105 * mm, spec.supplier, spec.customer
    total = None if spec.total is None else f"{spec.total:,.2f}".replace(",", " ")
    message = f"Rechnung {spec.number}" if spec.number else ""

    def corners(x: float, y: float, width: float, height: float) -> None:
        """An empty field for what the payer writes by hand."""
        pen.canvas.setLineWidth(0.75)
        for at, inwards in ((x, 8), (x + width, -8)):
            for level, down in ((y, 8), (y + height, -8)):
                pen.rule(at, at + inwards, level)
                _upright(pen, at, level, level + down)

    def details(x: float, y: float, width: float, size: float, more: str = "") -> None:
        leading = size + 1
        for heading, lines in (
            ("Konto / Zahlbar an", (_grouped(iban), supplier.name, *supplier.address)),
            ("Referenz", (f"{reference[:2]} {_grouped(reference[2:], 5)}",)),
            ("Zusätzliche Informationen", (more,) if more else ()),
            ("Zahlbar durch", (customer.name, *customer.address) if customer else ()),
        ):
            if lines:
                pen.text(x, heading, y=y, size=size - 2, bold=True)
                for line in lines:
                    y += leading
                    _fit(pen, x, y, line, width, size=size)
                y += 1.9 * leading
        if not customer:
            pen.text(x, "Zahlbar durch (Name/Adresse)", y=y, size=size - 2, bold=True)
            corners(x, y + 5, min(width, 65 * mm), 6.4 * leading)

    def amount(x: float, beside: float, size: float, field: tuple[float, float]) -> None:
        y = top + 70 * mm
        pen.text(x, "Währung", y=y, size=size - 2, bold=True)
        pen.text(beside, "Betrag", y=y, size=size - 2, bold=True)
        pen.text(x, spec.currency, y=y + size + 3, size=size)
        if total:
            pen.text(beside, total, y=y + size + 3, size=size)
        else:
            corners(beside, y + 3, *field)

    def party(someone: Party | None) -> tuple[str, ...]:
        if someone is None:
            return ("",) * 7
        street, house = someone.address[0].rsplit(" ", 1)
        code, town = someone.address[-1].split(" ", 1)
        return ("S", someone.name, street, house, code, town, "CH")

    _centred(pen, pen.width / 2, top - 4, "Vor der Einzahlung abzutrennen", 7)
    pen.canvas.setDash(3, 2)
    pen.rule(0, pen.width, top)
    _upright(pen, 62 * mm, top, pen.height)
    pen.canvas.setDash()
    pen.text(5 * mm, "Empfangsschein", y=top + 8.5 * mm, size=11, bold=True)
    details(5 * mm, top + 14 * mm, 52 * mm, 8)
    amount(5 * mm, 18 * mm, 8, (30 * mm, 10 * mm))
    pen.text(57 * mm, "Annahmestelle", y=top + 84 * mm, size=6, bold=True, right=True)
    pen.text(67 * mm, "Zahlteil", y=top + 8.5 * mm, size=11, bold=True)
    details(118 * mm, top + 8 * mm, 85 * mm, 10, message)
    amount(67 * mm, 83 * mm, 10, (40 * mm, 15 * mm))

    figure = "" if spec.total is None else str(spec.total)
    lines = ("SPC", "0200", "1", iban, *party(supplier), *party(None), figure, spec.currency)
    lines += (*party(customer), "QRR", reference, message, "EPD")
    _qr(pen, 67 * mm, top + 17 * mm, 46 * mm, "\n".join(lines))
    # The Swiss cross in the middle of the code.
    x, y = 90 * mm, top + 40 * mm
    for width, height, colour in ((11, 11, WHITE), (9.5, 9.5, BLACK), (6, 2, WHITE), (2, 6, WHITE)):
        _box(pen, (x - width, y - height, x + width, y + height), colour)


def _zahlteil(pen: Pen, spec: InvoiceSpec) -> None:
    """The name of the supplier on a dark band, and a payment slip below."""
    extra = random.Random(spec.supplier.tax_id)
    supplier, register = spec.supplier, spec.supplier.tax_id[2:]
    left, right, accent = 54.0, pen.width - 54, (0.09, 0.27, 0.33)
    phone = f"0{extra.choice((31, 41, 44, 52, 61, 71))} {_digits(extra, 3)} {_digits(extra, 2)} 01"
    account, order = _digits(extra, 5), _digits(extra, 6)
    ordered, delivered = _when(spec, -extra.randint(9, 25)), _when(spec, -extra.randint(1, 6))
    iban = f"CH{_digits(extra, 2)}{extra.randrange(30000, 32000)}{_digits(extra, 12)}"
    reference = f"{_digits(extra, 2)}00000000{account}{_digits(extra, 12)}"
    details = (
        ("Rechnungs-Nr.", spec.number),
        ("Datum", spec.issued and _day(spec, spec.issued)),
        ("Zahlbar bis", _day(spec, spec.due)),
        ("Kunden-Nr.", spec.customer and account),
        ("Ihre Bestellung", order),
        ("MWST-Nr.", f"CHE-{register[:3]}.{register[3:6]}.{register[6:]} MWST"),
    )
    columns = (
        (left, "Art.-Nr.", False),
        (106, "Bezeichnung", False),
        (352, "Anzahl", True),
        (424, "Preis", True),
        (464, "MWST", True),
        (right, f"Betrag {spec.currency}", True),
    )

    def money(value: Decimal) -> str:
        return spec.money(value, symbol=False).replace(",", "'")

    def band(page: int, pages: int) -> None:
        _box(pen, (0, 0, pen.width, 62), accent)
        _ink(pen, WHITE)
        _fit(pen, left, 38, supplier.name, 270, size=18, bold=True)
        contact = (", ".join(supplier.address), f"Tel. {phone}", f"www.{_site(supplier)}")
        _stack(pen, right, 25, contact, 11, size=8, right=True)
        _ink(pen)
        if pages > 1:
            pen.text(right, f"Seite {page} von {pages}", y=80, size=8, right=True)

    pages = _pages(len(spec.items), 30, 38, closing=21)
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
        band(page, len(pages))
        if page == 1:
            for row, (label, value) in enumerate(details):
                pen.text(left, label, y=106 + 13 * row)
                pen.text(134, value or "", y=106 + 13 * row)
            if spec.customer:
                _fit(pen, 338, 119, spec.customer.name, right - 338, size=11)
                _stack(pen, 338, 133, spec.customer.address, 14, size=11)
            pen.text(left, "Rechnung", y=212, size=17, bold=True)
            pen.text(left, f"Bestellung vom {ordered}, Lieferung vom {delivered}", y=227)
            pen.y = 256.0
        else:
            title = f"Rechnung {spec.number}" if spec.number else "Rechnung"
            pen.text(left, f"{title}, Fortsetzung", y=96, bold=True)
            pen.y = 124.0
        _box(pen, (left - 5, pen.y - 12, right + 5, pen.y + 6), (0.86, 0.9, 0.91))
        _row(pen, columns, bold=True)
        pen.y += 20
        pen.canvas.setStrokeGray(0.8)
        for item in (spec.items[index] for index in lines):
            values = (
                _article(item),
                item.description,
                f"{item.quantity} {_unit(item, 'CH')}",
                money(item.unit_price),
                f"{spec.tax_rate} %",
                money(item.amount),
            )
            _row(pen, columns, values)
            pen.rule(left - 5, right + 5, pen.y + 5)
            pen.y += 17
        pen.canvas.setStrokeGray(0)

    pen.y += 4
    taxed = "" if spec.subtotal is None else f" auf {money(spec.subtotal - spec.discount)}"
    for label, amount in (
        ("Zwischentotal", spec.subtotal),
        ("Rabatt 5 %", -spec.discount or None),
        (f"MWST {spec.tax_rate} %{taxed}", spec.tax),
        ("Versandkosten", spec.shipping or None),
    ):
        if amount is not None:
            pen.text(320, label)
            pen.text(right, money(amount), right=True)
            pen.y += 16
    if spec.total is not None:
        pen.rule(320, right + 5, pen.y - 11)
        pen.text(320, f"Rechnungstotal {spec.currency}", y=pen.y + 2, bold=True)
        pen.text(right, money(spec.total), y=pen.y + 2, bold=True, right=True)
        pen.y += 18
    pen.text(left, "Zahlbar innert 30 Tagen netto. Besten Dank für Ihren Auftrag!", y=pen.y + 10)
    _slip(pen, spec, iban, reference)


# --- French invoice from a free program --------------------------------------


def _emetteur(pen: Pen, spec: InvoiceSpec) -> None:
    """The details stand at the right edge, and the table reaches down to the totals."""
    extra = random.Random(spec.supplier.tax_id)
    supplier, customer, siren = spec.supplier, spec.customer, spec.supplier.tax_id[2:]
    left, right, navy, grey = 28.0, pen.width - 28, (0.0, 0.0, 0.24), (0.9, 0.9, 0.9)
    edges = (left, 350.0, 390.0, 454.0, 494.0, right)
    rate = f"{spec.tax_rate}%".replace(".", ",")
    phone = f"01 99 00 {_digits(extra, 2)} {_digits(extra, 2)}"
    code = f"CU2{extra.randrange(6)}{extra.randrange(1, 13):02}-{extra.randrange(1, 1000):05}"
    details = (
        ("Réf.", spec.number),
        ("Réf. client", _digits(extra, 7)),
        ("Date facturation", spec.issued and _day(spec, spec.issued)),
        ("Date échéance", _day(spec, spec.due)),
        ("Code client", customer and code),
    )
    company = "Société à responsabilité limitée (SARL)"
    if supplier.name.endswith(("S.A.", "S.A.S.")):
        company = "Société par actions simplifiée (SAS)"
    siret = f"{siren}000{_digits(extra, 2)}"
    trade = extra.choice(("4651Z", "4665Z", "4690Z", "6202A", "8211Z"))
    vat = f"FR{(12 + 3 * (int(siren) % 97)) % 97:02}{siren}"
    feet = (
        f"{company} - Capital de {extra.randrange(5, 90)} 000 € - SIRET : {siret}",
        f"NAF-APE : {trade} - RCS/RM : {_town(supplier)} B {_grouped(siren, 3)} - "
        f"Numéro TVA : {vat}",
    )

    def money(value: Decimal) -> str:
        return spec.money(value, symbol=False).replace(".", HARD_SPACE)

    def head() -> None:
        # Three rising bars for a logo.
        for bar, shade in enumerate(((0.35, 0.62, 0.8), (0.16, 0.42, 0.66), navy)):
            x = left + 14 * bar
            _box(pen, (x, 66 - 14 * bar, x + 11, 80), shade)
        _ink(pen, navy)
        pen.text(right, "Facture", y=42, size=13, bold=True, right=True)
        y = 57.0
        for label, value in details:
            if value:
                pen.text(right, f"{label} : {value}", y=y, bold=label == "Réf.", right=True)
                y += 12.5
        _ink(pen)

    def parties() -> None:
        pen.text(left + 2, "Émetteur :", y=136, size=8)
        _box(pen, (left, 140, 260, 238), grey)
        _fit(pen, left + 6, 154, supplier.name, 220, size=10, bold=True)
        site = _site(supplier)
        contact = (f"Tél. : {phone}", f"Email : facturation@{site}", f"Web : www.{site}")
        _stack(pen, left + 6, 167, (*supplier.address, "", *contact), 11.5)
        pen.text(287, "Adressé à :", y=136, size=8)
        _box(pen, (285, 140, right, 238), border=True)
        if customer:
            _fit(pen, 291, 154, customer.name, right - 297, size=10, bold=True)
            _stack(pen, 291, 167, customer.address, 11.5)

    def table(top: float, bottom: float) -> None:
        pen.text(right, "Montants exprimés en Euros", y=top - 4, size=7.5, right=True)
        pen.canvas.setStrokeGray(0.5)
        pen.rule(left, right, top + 15)
        _box(pen, (left, top, right, bottom), border=True)
        pen.text(left + 3, "Désignation", y=top + 10.5)
        for place, name in enumerate(("TVA", "P.U. HT", "Qté", "Total HT"), 1):
            _upright(pen, edges[place], top, bottom)
            _centred(pen, sum(edges[place : place + 2]) / 2, top + 10.5, name, 9)
        pen.canvas.setStrokeGray(0)

    pages = _pages(len(spec.items), 32, 40, closing=12)
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
        head()
        if page == 1:
            parties()
        top = 260.0 if page == 1 else 140.0
        table(top, 590 if page == len(pages) else 770)
        pen.y = top + 29
        for item in (spec.items[index] for index in lines):
            pen.text(left + 3, item.description)
            values = (rate, money(item.unit_price), str(item.quantity), money(item.amount))
            for edge, value in zip(edges[2:], values, strict=True):
                pen.text(edge - 4, value, right=True)
            pen.y += 15
        pen.rule(left, right, 798)
        for row, line in enumerate(feet):
            _centred(pen, pen.width / 2, 808 + 9 * row, line, 7)
        pen.text(right, f"{page}/{len(pages)}", y=826, size=7, right=True)

    pen.y = 604.0
    for label, amount in (("Total HT", spec.subtotal), (f"Total TVA {rate}", spec.tax)):
        if amount is not None:
            pen.text(edges[1] + 3, label)
            pen.text(right - 4, f"{money(amount)} €", right=True)
            pen.y += 14
    if spec.total is not None:
        _box(pen, (edges[1], pen.y - 10, right, pen.y + 4), grey)
        _ink(pen, navy)
        pen.text(edges[1] + 3, "Total TTC", bold=True)
        pen.text(right - 4, f"{money(spec.total)} €", bold=True, right=True)
        _ink(pen)

    pen.text(left, "Conditions de règlement :", y=604, size=8, bold=True)
    pen.text(145, "30 jours", y=604, size=8)
    pen.text(left, "Mode de règlement :", y=616, size=8, bold=True)
    pen.text(145, "Virement", y=616, size=8)
    transfer = "Règlement par virement sur le compte bancaire suivant :"
    pen.text(left, transfer, y=638, size=8, bold=True)
    account = ""
    for x, name, count in (
        (28, "Code banque", 5),
        (84, "Code guichet", 5),
        (140, "Numéro compte", 11),
        (210, "Clé", 2),
    ):
        part = _digits(extra, count)
        account += part
        pen.text(x, name, y=651, size=7)
        pen.text(x, part, y=661, size=8)
    iban = _grouped(f"FR{_digits(extra, 2)}{account}")
    _stack(pen, left, 675, (f"Code IBAN : {iban}", "Code BIC/SWIFT : AGRIFRPP839"), 11, size=8)
    legal = (
        "En cas de retard de paiement, une pénalité égale à trois fois le taux d'intérêt légal "
        "sera exigible (article L441-10 du Code de commerce), ainsi qu'une indemnité forfaitaire "
        "de 40 € pour frais de recouvrement. Pas d'escompte pour paiement anticipé. TVA acquittée "
        "sur les débits. Opérations : livraisons de biens et prestations de services."
    )
    _stack(pen, left, 740, simpleSplit(legal, pen.font, 7.5, right - left), 10, size=7.5)


# --- Copy of an Italian electronic invoice -----------------------------------


def _cortesia(pen: Pen, spec: InvoiceSpec) -> None:
    """Small type in tables, one below the other, as the electronic invoice is structured."""
    extra = random.Random(spec.supplier.tax_id)
    left, right, cyan = 28.0, pen.width - 28, (0.88, 1.0, 1.0)
    recipient = "".join(extra.choice("ABCDEFGHJKLMNPQRSTUVWXYZ123456789") for _ in range(7))
    bank = extra.choice(("Banca Popolare", "Cassa di Risparmio", "Credito Cooperativo"))
    iban = f"IT{_digits(extra, 2)}{extra.choice('ABCDEFGH')}0{_digits(extra, 21)}"
    rate = _comma(Decimal(spec.tax_rate))

    def money(value: Decimal | None) -> str:
        return "" if value is None else spec.money(value, symbol=False)

    def person(x: float, title: str, party: Party | None, mail: str, *more: str) -> None:
        """A box with the title and, below it, one or two fields in each row."""
        _box(pen, (x, 34, x + 264, 158), border=True, radius=9)
        pen.text(x + 8, title, y=48, size=9, bold=True)
        if party is None:
            return
        vat = f"0{party.tax_id[2:]}{party.tax_id[-1]}"
        code, _, place = party.address[-1].partition(", ")
        town, _, province = place.rstrip(")").rpartition(" (")
        rows = (
            (f"Identificativo fiscale ai fini IVA: IT{vat}",),
            (f"Codice fiscale: {vat}",),
            (f"Denominazione: {party.name}",),
            *((field,) for field in more),
            (f"Indirizzo: {' '.join(party.address[:-1])}",),
            (f"Comune: {town}", f"Provincia: {province}"),
            (f"Cap: {code}", "Nazione: IT"),
            (f"{mail}: amministrazione@{_site(party)}",),
        )
        for row, fields in enumerate(rows):
            at, y = x + 8, 62 + 11.5 * row
            for label, value in (field.split(": ", 1) for field in fields):
                pen.text(at, f"{label}:", y=y)
                at += pen.canvas.stringWidth(f"{label}: ", pen.font, pen.body)
                _fit(pen, at, y, value, x + 258 - at, bold=True)
                at += pen.canvas.stringWidth(f"{value}   ", pen.bold_font, pen.body)

    def table(y: float, columns: dict[str, tuple[float, str]], *rows: Sequence[str]) -> float:
        """Headings on light blue, and rows below them. Returns where it ends.

        A column has a width and a letter for where its values stand: l, m or r.
        """
        bottom, x = y + 17 + 13 * len(rows), left
        pen.canvas.setLineWidth(0.5)
        _box(pen, (left, y, right, y + 13), cyan, border=True)
        _box(pen, (left, y + 13, right, bottom), border=True)
        for index, (heading, (width, align)) in enumerate(columns.items()):
            # The last column takes the rest.
            width = width or right - x
            _centred(pen, x + width / 2, y + 9.5, heading, 7)
            _upright(pen, x, y, bottom)
            for row, values in enumerate(rows):
                at = y + 24 + 13 * row
                if align == "m":
                    _centred(pen, x + width / 2, at, values[index], pen.body)
                else:
                    ends = align == "r"
                    pen.text(x + width - 4 if ends else x + 4, values[index], y=at, right=ends)
            x += width
        return bottom

    document = {
        "Tipologia documento": (150, "l"),
        "Art. 73": (50, "m"),
        "Numero documento": (130, "m"),
        "Data documento": (95, "m"),
        "Codice destinatario": (0, "m"),
    }
    goods = {
        "Cod. articolo": (56, "l"),
        "Descrizione": (206, "l"),
        "Quantità": (46, "r"),
        "Prezzo unitario": (60, "r"),
        "UM": (34, "m"),
        "Sconto o magg.": (56, "r"),
        "%IVA": (34, "r"),
        "Prezzo totale": (0, "r"),
    }
    taxes = {
        "esigibilità iva / riferimenti normativi": (200, "l"),
        "%IVA": (45, "r"),
        "Spese accessorie": (80, "r"),
        "Totale imponibile": (107, "r"),
        "Totale imposta": (0, "r"),
    }
    sums = {
        "Importo bollo": (110, "r"),
        "Sconto/Maggiorazione": (125, "r"),
        "Arrotondamento": (90, "r"),
        "Valuta": (60, "m"),
        "Totale documento": (0, "r"),
    }
    payment = {
        "Modalità pagamento": (100, "l"),
        "IBAN": (165, "l"),
        "Istituto": (100, "l"),
        "Data scadenza": (80, "m"),
        "Importo": (0, "r"),
    }

    # The order and the delivery note stand in rows of their own above the goods.
    order = f"Vs.Ord. {_digits(extra, 5)} del {_when(spec, -extra.randint(9, 30))}"
    note = f"DDT {_digits(extra, 4)} del {_when(spec, -extra.randint(1, 5))}"
    lines = [("", text, "", "", "", "", "", "") for text in (order, note)]
    for item in spec.items:
        values = (_article(item), item.description, _comma(item.quantity), money(item.unit_price))
        lines.append((*values, _unit(item, "IT"), "", rate, money(item.amount)))

    supplier, customer = "Cedente/prestatore (fornitore)", "Cessionario/committente (cliente)"
    person(left, supplier, spec.supplier, "Email", "Regime fiscale: RF01 Ordinario")
    person(right - 264, customer, spec.customer, "Pec")
    issued = _day(spec, spec.issued) if spec.issued else ""
    y = table(170, document, ("TD01 (fattura)", "", spec.number or "", issued, recipient))
    pages = _pages(len(lines), 41, 54, closing=10)
    for page, rows in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
            y = 22.0
        y = table(y + 12, goods, *(lines[index] for index in rows))
        pen.text(right, f"Pagina {page} di {len(pages)}", y=826, size=7, right=True)

    _centred(pen, pen.width / 2, y + 20, "RIEPILOGHI IVA E TOTALI", 9, bold=True)
    vat = ("I (esigibilità immediata)", rate, "", money(spec.subtotal), money(spec.tax))
    y = table(y + 26, taxes, vat)
    y = table(y, sums, ("", "", "", spec.currency, money(spec.total)))
    due = _day(spec, spec.due)
    y = table(y + 12, payment, ("MP05 Bonifico", iban, bank, due, money(spec.total)))
    legal = (
        "Copia di cortesia priva di valore ai fini fiscali e giuridici ai sensi dell'articolo 21 "
        "del D.P.R. 633/72. L'originale è consultabile presso l'indirizzo PEC o il codice SDI "
        "registrato, oppure nell'area riservata Fatture e Corrispettivi dell'Agenzia delle "
        "Entrate."
    )
    _stack(pen, left, y + 16, simpleSplit(legal, pen.font, 7, right - left), 9, size=7)


# --- Letter paper of a small Dutch company -----------------------------------


DUTCH_MONTHS = (
    "januari",
    "februari",
    "maart",
    "april",
    "mei",
    "juni",
    "juli",
    "augustus",
    "september",
    "oktober",
    "november",
    "december",
)


def _briefpapier(pen: Pen, spec: InvoiceSpec) -> None:
    """The supplier in a column on the right, the sums below the descriptions."""
    extra = random.Random(spec.supplier.tax_id)
    supplier, register = spec.supplier, spec.supplier.tax_id[2:]
    left, right, side, accent = 57.0, 412.0, 442.0, (0.0, 0.42, 0.42)
    bank = extra.choice(("RABO", "TRIO"))
    iban = _grouped(f"NL{_digits(extra, 2)}{bank}0{_digits(extra, 9)}")
    phone = f"0{extra.choice((10, 13, 30, 40, 50, 70, 85))} {_digits(extra, 3)} {_digits(extra, 4)}"
    details = (
        ("Factuurnummer", spec.number),
        ("Factuurdatum", spec.issued and _day(spec, spec.issued)),
        ("Uw referentie", f"{extra.choice(('PO', 'IO', 'OPD'))}-{_digits(extra, 5)}"),
        ("Vervaldatum", _day(spec, spec.due)),
    )
    columns = (
        (left, "Aantal", False),
        (98, "Omschrijving", False),
        (301, "Tarief", True),
        (381, "Totaal", True),
        (right, "Btw", True),
    )
    text, price, total = (column[0] for column in columns[1:4])

    def address(party: Party) -> tuple[str, str]:
        street, code, town = party.address
        return street, f"{code[:4]} {code[4:].strip()}  {town}"

    def euros(x: float, value: Decimal, bold: bool = False) -> None:
        """The sign stands at the left edge of the column, the figures at the right one."""
        pen.text(x - 58, "€", bold=bold)
        pen.text(x, spec.money(value, symbol=False), bold=bold, right=True)

    def paper(first: bool) -> None:
        initials = [word[0] for word in supplier.name.upper().split() if word[0].isalpha()]
        _ink(pen, accent)
        pen.canvas.circle(side + 21, pen.height - 62, 21, stroke=0, fill=1)
        _ink(pen, WHITE)
        _centred(pen, side + 21, 67.5, "".join(initials[:2]), 16, bold=True)
        _ink(pen, accent)
        # A long name is set in smaller type, and a very long one on two lines.
        name, width = printable(supplier.name), pen.width - 24 - side
        fits = pen.canvas.stringWidth(name, pen.bold_font, 8) <= width
        names = [name] if fits else simpleSplit(name, pen.bold_font, 9, width)
        for row, line in enumerate(names):
            _fit(pen, side, 104 + 11.5 * row, line, width, size=10, bold=True)
        if first:
            contact = (f"T {phone}", f"E info@{_site(supplier)}", f"I www.{_site(supplier)}")
            numbers = (f"KvK {register[:8]}", f"Btw-id NL{register}B01")
            account = ("IBAN", iban, f"BIC {bank}NL2U")
            lines = (*address(supplier), "", *contact, "", *numbers, "", *account)
            _stack(pen, side, 106.5 + 11.5 * len(names), lines, 11.5, width, size=8)
        _ink(pen)

    def letter() -> None:
        if spec.customer:
            desk = "T.a.v. de crediteurenadministratie"
            lines = (spec.customer.name, desk, *address(spec.customer))
            _stack(pen, left, 118, lines, 13.5, size=10.5)
        _ink(pen, accent)
        pen.text(left, "Factuur", y=226, size=24)
        _ink(pen)
        y = 254.0
        for label, value in details:
            if value:
                pen.text(left, label, y=y)
                pen.text(150, value, y=y)
                y += 14

    for page, lines in enumerate(_pages(len(spec.items), 22, 35, closing=6), 1):
        if page == 1:
            paper(first=True)
            letter()
            pen.y = 340.0
        else:
            pen.next_page()
            paper(first=False)
            title = f"Factuur {spec.number}" if spec.number else "Factuur"
            pen.text(left, f"{title}, pagina {page}", y=62)
            pen.y = 104.0
        _row(pen, columns, bold=True)
        pen.canvas.setStrokeColorRGB(*accent)
        pen.rule(left, right, pen.y + 6)
        pen.canvas.setStrokeGray(0)
        pen.y += 21
        for item in (spec.items[index] for index in lines):
            hours = " uur" if item.description == "Consulting services" else ""
            pen.text(left, f"{item.quantity}{hours}")
            pen.text(text, item.description)
            euros(price, item.unit_price)
            euros(total, item.amount)
            pen.text(right, f"{spec.tax_rate}%" if spec.tax_rate else "verl.", right=True)
            pen.y += 18

    pen.rule(text, right, pen.y - 9)
    pen.y += 7
    if spec.subtotal is not None:
        pen.text(text, "Totaal exclusief btw")
        euros(total, spec.subtotal)
        pen.y += 16
    if spec.tax is not None:
        over = f" over € {spec.money(spec.subtotal, symbol=False)}" if spec.subtotal else ""
        pen.text(text, f"{spec.tax_rate}% btw{over}")
        euros(total, spec.tax)
        pen.y += 16
    if not spec.tax_rate:
        # The customer pays the tax to the state, so none is charged.
        number = f" naar NL{spec.customer.tax_id[2:]}B01" if spec.customer else ""
        pen.text(text, f"Btw verlegd{number}")
        pen.y += 16
    if spec.total is not None:
        pen.rule(total - 62, total, pen.y - 10)
        pen.y += 3
        pen.text(text, "Totaal te voldoen", bold=True)
        euros(total, spec.total, bold=True)
        pen.y += 16
    number = f"factuurnummer {spec.number}" if spec.number else "het factuurnummer"
    request = (
        f"Wij verzoeken u het bedrag vóór {_day(spec, spec.due)} over te maken op {iban} "
        f"t.n.v. {supplier.name}, onder vermelding van {number}."
    )
    terms = (
        "Op al onze leveringen en diensten zijn onze algemene voorwaarden van toepassing, "
        f"gedeponeerd bij de Kamer van Koophandel onder nummer {register[:8]}."
    )
    width = right - left
    _stack(pen, left, pen.y + 22, simpleSplit(request, pen.font, pen.body, width), 13)
    _stack(pen, left, 792, simpleSplit(terms, pen.font, 7.5, width), 10, size=7.5)


# --- Portuguese bookkeeping program ------------------------------------------


def _resumo(pen: Pen, spec: InvoiceSpec) -> None:
    """Small headings above their values, and all totals of the program at the bottom."""
    extra = random.Random(spec.supplier.tax_id)
    supplier, customer = spec.supplier, spec.customer
    left, right, bottom = 40.0, pen.width - 40, 612.0
    ours, theirs = (party and f"5{party.tax_id[2:10]}" for party in (supplier, customer))
    rate, nothing = _comma(Decimal(spec.tax_rate)), Decimal(0)
    taxed = None if spec.subtotal is None else spec.subtotal - spec.discount
    letters = "abcdefghkmnpqrstuvxyzABCDEFGHKLMNPQRSTUVXYZ"
    signature = "".join(extra.choice(letters) for _ in range(4))
    certificate, account = _digits(extra, 4), _digits(extra, 5)
    # A code from the tax office, and the consecutive number of the invoice.
    series = "".join(extra.choice("BCDFGHJKMNPQRTVWXYZ23456789") for _ in range(8))
    atcud = spec.number and f"{series}-{spec.number.rpartition('-')[2].lstrip('ABCDEFGH0')}"

    def money(value: Decimal | None) -> str:
        return "" if value is None else spec.money(value, symbol=False)

    about = (
        *supplier.address,
        f"Telef. 2{_digits(extra, 2)} {_digits(extra, 3)} {_digits(extra, 3)}",
        f"geral@{_site(supplier)}",
        f"Capital Social {money(Decimal(extra.randrange(5, 90) * 1000))} EUR",
        f"Cons. Reg. Com. {_town(supplier)}, Matrícula {ours}",
        f"Contribuinte N.º: {ours}",
    )
    strips = (
        (
            (left + 3, "V/N.º Contrib.", theirs),
            (130, "Requisição", _digits(extra, 5)),
            (215, "Moeda", spec.currency),
            (290, "Câmbio", "1,00"),
            (365, "Data", spec.issued and _day(spec, spec.issued)),
            (460, "Vencimento", _day(spec, spec.due)),
        ),
        (
            (left + 3, "Desc. Cli.", "5,00" if spec.discount else "0,00"),
            (130, "Desc. Fin.", "0,00"),
            (215, "Condição Pagamento", "Fatura a 30 dias"),
            (365, "N.º Cliente", customer and account),
        ),
    )
    columns = (
        (left + 3, "Artigo", False),
        (88, "Descrição", False),
        (314, "Qtd.", True),
        (322, "Un.", False),
        (410, "Pr. Unitário", True),
        (446, "Desc.", True),
        (484, "IVA", True),
        (right - 3, "Valor", True),
    )
    totals = (
        ("Mercadoria/Serviços", spec.subtotal),
        ("Descontos Comerciais", spec.discount),
        ("Desconto Financeiro", nothing),
        ("Portes", spec.shipping),
        ("Outros Serviços", nothing),
        ("Adiantamentos", nothing),
        ("Acerto", nothing),
        ("IVA", spec.tax),
    )
    transport = (
        f"Carga: N/ Morada, {_when(spec, 1)} 09:30",
        f"Descarga: V/ Morada     Matrícula: {_digits(extra, 2)}-TL-{_digits(extra, 2)}",
        "Só se aceitam reclamações no prazo de 8 dias após a receção da mercadoria.",
        f"Pagamento por transferência bancária: {_grouped(f'PT50{_digits(extra, 21)}')}",
    )
    # The law says what has to be in the code, and in what order. Each rate has its own fields.
    base = {6: 3, 13: 5}.get(int(spec.tax_rate), 7)
    fields = {
        "A": ours,
        "B": theirs or "999999990",
        "C": "PT",
        "D": "FT",
        "E": "N",
        "F": spec.issued and f"{spec.issued:%Y%m%d}",
        "G": spec.number and f"FT {spec.number}",
        "H": atcud,
        "I1": "PT",
        "I2": spec.shipping or None,
        f"I{base}": taxed,
        f"I{base + 1}": spec.tax,
        "N": spec.tax,
        "O": spec.total,
        "Q": signature,
        "R": certificate,
    }
    code = "*".join(f"{key}:{value}" for key, value in fields.items() if value is not None)

    def form(page: int, pages: int) -> None:
        _fit(pen, left, 48, supplier.name, 290, size=13, bold=True)
        _stack(pen, left, 61, about, 11.5)
        if atcud:
            pen.text(right, f"ATCUD:{atcud}", y=44, size=8, right=True)
        _qr(pen, right - 82, 49, 82, code)
        pen.text(320, "Exmo.(s) Sr.(s)", y=156)
        if customer:
            _fit(pen, 320, 171, customer.name, right - 320, size=11, bold=True)
            _stack(pen, 320, 185, customer.address, 13, right - 320, size=10)
        title = f"Fatura N.º {spec.number}" if spec.number else "Fatura"
        pen.text(left, title, y=236, size=13, bold=True)
        pen.text(right, f"Original     Pág. {page}/{pages}", y=236, right=True)
        for row, cells in enumerate(strips):
            top = 243 + 26 * row
            pen.rule(left, right, top)
            for x, label, value in cells:
                pen.text(x, label, y=top + 9.5, size=7.5)
                pen.text(x, value or "", y=top + 21)
        pen.canvas.setLineWidth(1.2)
        for y in (297, 312, bottom):
            pen.canvas.line(left, pen.height - y, right, pen.height - y)
        _row(pen, columns, y=307.5, size=8.5, bold=True)
        program = f"{signature}-Processado por Programa Certificado n.º {certificate}/AT"
        pen.text(left, program, y=bottom + 10, size=7.5)

    pages = _pages(len(spec.items), 19, 19)
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
        form(page, len(pages))
        pen.y = 327.0
        for item in (spec.items[index] for index in lines):
            values = (
                f"A{_article(item)}",
                item.description,
                _comma(item.quantity),
                _unit(item, "PT"),
                money(item.unit_price),
                "0,00",
                rate,
                money(item.amount),
            )
            _row(pen, columns, values)
            pen.y += 14
        if page < len(pages):
            pen.text(right, f"Continua na página {page + 1}", y=bottom + 24, right=True)

    pen.text(left, "Quadro Resumo do IVA", y=642, bold=True)
    summary = ((left, "Taxa/Valor", False), (190, "Incid./Qtd.", True), (262, "Total", True))
    _row(pen, summary, y=655, size=8.5)
    _row(pen, summary, (f"IVA ({rate})", money(taxed), money(spec.tax)), y=667, size=8.5)
    if spec.shipping:
        # Postage paid on behalf of the customer isn't taxed.
        untaxed = "" if spec.tax is None else "0,00"
        _row(pen, summary, ("Isento (0,00)", money(spec.shipping), untaxed), y=679, size=8.5)
        pen.text(left, "M01 - Artigo 16.º, n.º 6 do CIVA", y=692, size=7.5)
    _stack(pen, left, 760, transport, 11, size=8)
    for row, (label, amount) in enumerate(totals):
        pen.text(350, label, y=642 + 12 * row)
        pen.text(right - 3, money(amount), y=642 + 12 * row, right=True)
    _box(pen, (346, 731, right, 749), border=True)
    pen.text(350, f"Total ( {spec.currency} )", y=744, size=11, bold=True)
    pen.text(right - 3, money(spec.total), y=744, size=11, bold=True, right=True)


NUMERIC_AND_LONG = ("%d.%m.%Y", "%d. %B %Y")

OTHERS_3: dict[str, Layout] = {
    "handwerk": Layout(
        title="German, a craftsman's letter",
        draw=_handwerk,
        size=A4,
        font="Times-Roman",
        body=10,
        # Without tax where the customer owes it, as between builders.
        locale=Locale(
            "de_DE", "EUR", "€", True, NUMERIC_AND_LONG, ("19", "19", "19", "0"), GERMAN_MONTHS
        ),
    ),
    "zahlteil": Layout(
        title="Swiss, in German, with a payment slip",
        draw=_zahlteil,
        size=A4,
        font="Helvetica",
        body=9,
        locale=Locale(
            "de_CH", "CHF", "CHF", False, NUMERIC_AND_LONG, ("8.1", "8.1", "2.6"), GERMAN_MONTHS
        ),
        adjustable=True,
    ),
    "emetteur": Layout(
        title="French, with the totals at the foot of the page",
        draw=_emetteur,
        size=A4,
        font="Helvetica",
        body=9,
        locale=Locale("fr_FR", "EUR", "€", True, ("%d/%m/%Y",), ("20", "20", "10", "5.5")),
    ),
    "cortesia": Layout(
        title="Italian, copy of an electronic invoice",
        draw=_cortesia,
        size=A4,
        font="Helvetica",
        body=8,
        locale=Locale("it_IT", "EUR", "€", True, ("%d-%m-%Y",), ("22", "22", "10")),
    ),
    "briefpapier": Layout(
        title="Dutch, with the supplier in a column on the right",
        draw=_briefpapier,
        size=A4,
        font="Helvetica",
        body=9.5,
        # Without tax where the customer owes it.
        locale=Locale(
            "nl_NL",
            "EUR",
            "€",
            True,
            ("%d %B %Y", "%d-%m-%Y"),
            ("21", "21", "9", "0"),
            DUTCH_MONTHS,
        ),
    ),
    "resumo": Layout(
        title="Portuguese, with a summary of the tax",
        draw=_resumo,
        size=A4,
        font="Helvetica",
        body=9,
        locale=Locale("pt_PT", "EUR", "€", True, ("%Y-%m-%d", "%d-%m-%Y"), ("23", "23", "13", "6")),
        adjustable=True,
    ),
}
