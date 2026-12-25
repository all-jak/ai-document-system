"""Six invoice layouts for the final measurement, drawn without knowing the extraction.

They imitate what ordinary suppliers in six countries send:

- an Irish wholesaler's form, with an analysis of the VAT at the foot,
- a Malaysian trading company's invoice, with a letterhead and the total in words,
- a Canadian online service's PDF, as billing providers make it, with a link to pay,
- a Swiss letter in German, with the payment part and its QR code to cut off below,
- an Italian printed form that a computer types the values into,
- a Dutch web shop's page, with coloured bands at the top and at the bottom.

The values are printed as the spec gives them, and what it leaves out stays off the page.
Account numbers, orders and the like are made up, always the same ones for the same supplier.
"""

from __future__ import annotations

import random
import re
import unicodedata
import zlib
from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from decimal import Decimal

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit

from evaluation.drawing import Layout, Locale, Pen, printable
from evaluation.invoices import InvoiceSpec, Party

# --- Helpers -----------------------------------------------------------------

Shade = tuple[float, float, float]
BLACK, WHITE = (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)

Column = tuple[str, float, str]
"""Its heading, its place, and on which side of the place the text is, as in ``_put``."""


def _spread(
    heights: Sequence[float], first: float, later: float, closing: float = 0
) -> list[range]:
    """Share the lines out among pages. What closes the invoice stays with the last line."""
    pages, start, room = [], 0, first
    for index, height in enumerate(heights):
        needed = height + (closing if index == len(heights) - 1 else 0)
        if index > start and needed > room:
            pages.append(range(start, index))
            start, room = index, later
        room -= height
    return [*pages, range(start, len(heights))]


def _put(
    pen: Pen,
    x: float,
    y: float,
    text: str,
    side: str = "l",
    *,
    size: float = 0,
    bold: bool = False,
    width: float = 0,
    ink: Shade = BLACK,
) -> None:
    """Text that starts at x (l), ends there (r) or is centred on it (c).

    It gets smaller type if it is too long for the width.
    """
    size = size or pen.body
    font = pen.bold_font if bold else pen.font
    length = pen.canvas.stringWidth(printable(text), font, size)
    if width and length > width:
        size, length = size * width / length, width
    pen.canvas.setFillColorRGB(*ink)
    pen.text(x - length * {"l": 0, "r": 1, "c": 0.5}[side], text, y=y, size=size, bold=bold)
    pen.canvas.setFillColorRGB(*BLACK)


def _below(
    pen: Pen, x: float, y: float, lines: Iterable[str], leading: float, side: str = "l", **style
) -> float:
    """Lines below each other. Returns the place of the next one."""
    for line in lines:
        _put(pen, x, y, line, side, **style)
        y += leading
    return y


def _cells(pen: Pen, columns: Sequence[Column], values: Iterable[str], **style) -> None:
    for (_, x, side), value in zip(columns, values, strict=True):
        _put(pen, x, pen.y, value, side, **style)


def _heads(columns: Sequence[Column]) -> list[str]:
    return [heading for heading, _, _ in columns]


def _fill(pen: Pen, x0: float, top: float, x1: float, bottom: float, shade: Shade) -> None:
    pen.canvas.setFillColorRGB(*shade)
    pen.canvas.rect(x0, pen.height - bottom, x1 - x0, bottom - top, stroke=0, fill=1)
    pen.canvas.setFillColorRGB(*BLACK)


def _frame(pen: Pen, x0: float, top: float, x1: float, bottom: float) -> None:
    pen.canvas.setLineWidth(0.6)
    pen.canvas.rect(x0, pen.height - bottom, x1 - x0, bottom - top)


def _upright(pen: Pen, places: Iterable[float], top: float, bottom: float) -> None:
    for x in places:
        pen.canvas.line(x, pen.height - top, x, pen.height - bottom)


def _plain(spec: InvoiceSpec, value: Decimal | None) -> str:
    """An amount without its currency, or nothing if the invoice leaves it out."""
    return "" if value is None else spec.money(value, symbol=False)


def _before(spec: InvoiceSpec, days: int) -> date:
    """So many days before the invoice, for the order or the delivery."""
    return spec.due - timedelta(days=30 + days)


def _digits(source: random.Random, count: int) -> str:
    return str(source.randrange(10 ** (count - 1), 10**count))


def _grouped(text: str, size: int = 4) -> str:
    return " ".join(text[start : start + size] for start in range(0, len(text), size))


def _mail(box: str, party: Party) -> str:
    """The company's first word makes the address, without accents and hyphens."""
    word = unicodedata.normalize("NFKD", party.name.split()[0]).encode("ascii", "ignore").decode()
    return f"{box}@{''.join(filter(str.isalnum, word)).lower()}.example"


def _article(description: str, digits: int) -> str:
    """An article number, always the same one for the same article."""
    return f"{zlib.crc32(description.encode()) % 10**digits:0{digits}}"


# What an article is sold by, in Ireland, in Malaysia, in Switzerland and in Italy.
# Everything else is sold by the piece.
PIECE = ("Each", "UNIT", "Stk.", "NR")
UNITS = {
    "Copier paper A4, 80 gsm": ("Box", "BOX", "Ktn.", "SC"),
    "Packing tape, 50 m": ("Roll", "ROLL", "Rolle", "RT"),
    "Safety gloves, pair": ("Pair", "PAIR", "Paar", "PA"),
    "Coffee beans, 1 kg": ("Bag", "PKT", "Btl.", "CF"),
    "Consulting services": ("Hour", "HOUR", "Std.", "HR"),
    "Annual software licence": ("Year", "YEAR", "Jahr", "AN"),
    "Cloud hosting, monthly": ("Month", "MTH", "Mt.", "ME"),
    "Site survey": ("Job", "LOT", "Psch.", "CO"),
    "Freight handling": ("Job", "LOT", "Psch.", "CO"),
    "Translation, per page": ("Page", "PAGE", "Seite", "PG"),
}
IRELAND, MALAYSIA, SWITZERLAND, ITALY = range(4)


def _unit(description: str, country: int) -> str:
    return UNITS.get(description, PIECE)[country]


# --- Irish wholesaler --------------------------------------------------------


def _irish(party: Party) -> tuple[str, ...]:
    """The address comes on one line. Street, town and postcode get one each."""
    found = re.fullmatch(r"(.+ Street) (\w{3}) ?(\w{4}) (.+)", " ".join(party.address))
    if not found:
        return party.address
    street, area, house, town = found.groups()
    return street, town, f"{area} {house}"


def _carriage(pen: Pen, spec: InvoiceSpec) -> None:
    """Boxes above, a framed table, and an analysis of the VAT beside the totals."""
    extra = random.Random(spec.supplier.tax_id)
    left, right, green = 34.0, pen.width - 34, (0.08, 0.32, 0.25)
    address = ", ".join(_irish(spec.supplier))
    phone = f"({extra.choice(('01', '021', '061', '091'))}) 455 {extra.randrange(10000):04}"
    vat_number = f"IE{_digits(extra, 7)}{extra.choice('ABDFHKLMNT')}H"
    iban = _grouped(f"IE{_digits(extra, 2)}{extra.choice(('AIBK', 'BOFI'))}{_digits(extra, 14)}")
    company, order, docket = (_digits(extra, count) for count in (6, 5, 6))
    account = f"{extra.randrange(1000):03}"
    directors = extra.sample(("P. Nolan", "M. Byrne", "A. Doyle", "S. Walsh", "C. Keane"), 2)
    details = (
        ("Invoice No.", spec.number),
        ("Invoice/Tax Date", spec.issued and spec.day(spec.issued)),
        ("Account No.", spec.customer and f"{spec.customer.name[:3].upper()}{account}"),
        ("Your Order No.", order),
        ("Docket No.", docket),
        ("Payment Due", spec.day(spec.due)),
    )
    columns = (
        ("Product Code", 38, "l"),
        ("Description", 102, "l"),
        ("Unit", 288, "l"),
        ("Qty", 352, "r"),
        ("Price €", 408, "r"),
        ("Disc %", 446, "r"),
        ("Net Value €", 515, "r"),
        ("VAT %", right - 5, "r"),
    )

    def heading(page: int, pages: int) -> None:
        _put(pen, left, 54, spec.supplier.name, size=18, bold=True, width=360, ink=green)
        _put(pen, right, 54, "INVOICE", "r", size=21, bold=True, ink=green)
        contact = (
            address,
            f"Tel: {phone}   Email: {_mail('sales', spec.supplier)}",
            f"VAT Reg. No. {vat_number}",
        )
        _below(pen, left, 69, contact, 11.5, size=8.5)
        _put(pen, right, 69, f"Page {page} of {pages}", "r", size=8.5)
        for x0, x1, title in ((left, 202, "Invoice To"), (210, 378, "Deliver To")):
            _fill(pen, x0, 108, x1, 122, green)
            _frame(pen, x0, 108, x1, 192)
            _put(pen, x0 + 5, 118, title, size=8.5, bold=True, ink=WHITE)
            if spec.customer:
                lines = (spec.customer.name, *_irish(spec.customer))
                _below(pen, x0 + 5, 136, lines, 13, width=x1 - x0 - 10)
        for y, (label, value) in enumerate(details):
            top = 108 + 14 * y
            _frame(pen, 386, top, right, top + 14)
            _put(pen, 391, top + 10, label, size=8.5)
            _put(pen, right - 5, top + 10, value or "", "r", bold=label == "Invoice No.")

    pages = _spread([15.0] * len(spec.items), 556, 556, closing=196)
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
        heading(page, len(pages))
        bottom = 590 if page == len(pages) else 786
        _fill(pen, left, 204, right, 220, green)
        _frame(pen, left, 204, right, bottom)
        _upright(pen, (98, 284, 318, 356, 412, 450, 519), 204, bottom)
        pen.y = 215.0
        _cells(pen, columns, _heads(columns), size=8.5, bold=True, ink=WHITE)
        pen.y = 234.0
        for item in (spec.items[index] for index in lines):
            values = (
                f"{item.description[:3].upper()}{_article(item.description, 4)}",
                item.description,
                _unit(item.description, IRELAND),
                str(item.quantity),
                _plain(spec, item.unit_price),
                "0.00",
                _plain(spec, item.amount),
                f"{spec.tax_rate:.2f}",
            )
            _cells(pen, columns, values)
            pen.y += 15
        if page < len(pages):
            _put(pen, right, 798, "Continued overleaf", "r", size=8.5)

    if spec.subtotal is not None and spec.tax is not None:
        analysis = (("VAT Rate", 80, "r"), ("Goods", 150, "r"), ("VAT", 214, "r"))
        rates = [(spec.tax_rate, spec.subtotal - spec.discount, spec.tax)]
        if spec.shipping:  # which is free of VAT here
            rates.append((Decimal(0), spec.shipping, Decimal(0)))
        _put(pen, left, 606, "VAT Analysis", bold=True)
        pen.y = 620.0
        _cells(pen, analysis, _heads(analysis), size=8.5)
        pen.rule(left, 214, pen.y + 4)
        for rate, goods, tax in rates:
            pen.y += 14
            _cells(pen, analysis, (f"{rate:.2f}%", _plain(spec, goods), _plain(spec, tax)))
    y = 600.0
    for label, amount in (
        ("Goods Total", spec.subtotal),
        ("Less Discount", -spec.discount),
        ("Carriage", spec.shipping),
        ("VAT", spec.tax),
    ):
        if amount is not None:
            _frame(pen, 386, y, right, y + 16)
            _put(pen, 391, y + 11.5, label)
            _put(pen, right - 5, y + 11.5, _plain(spec, amount), "r")
            y += 16
    if spec.total is not None:
        _fill(pen, 386, y, right, y + 21, green)
        _put(pen, 391, y + 14.5, "Invoice Total EUR", size=10.5, bold=True, ink=WHITE)
        total = spec.money(spec.total)
        _put(pen, right - 5, y + 14.5, total, "r", size=10.5, bold=True, ink=WHITE)
    terms = (
        f"Terms: strictly 30 days from date of invoice. EFT payments to IBAN {iban}.",
        "Shortages or damage must be notified within 3 working days of delivery.",
        "Goods remain our property until they are paid for in full. E&OE.",
    )
    _below(pen, left, 722, terms, 12, size=8.5)
    pen.rule(left, right, 768)
    registered = (
        f"{spec.supplier.name}. Registered in Ireland No. {company}. "
        f"Registered office: {address}. Directors: {', '.join(directors)}."
    )
    _below(pen, left, 779, simpleSplit(registered, pen.font, 7.5, right - left), 9.5, size=7.5)


# --- Malaysian trading company -----------------------------------------------


ONES = (
    "ZERO ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN ELEVEN TWELVE THIRTEEN FOURTEEN "
    "FIFTEEN SIXTEEN SEVENTEEN EIGHTEEN NINETEEN"
)
TENS = "TWENTY THIRTY FORTY FIFTY SIXTY SEVENTY EIGHTY NINETY"


def _in_words(number: int) -> str:
    for size, name in ((1_000_000, "MILLION"), (1000, "THOUSAND"), (100, "HUNDRED")):
        if number >= size:
            words = f"{_in_words(number // size)} {name}"
            return f"{words} {_in_words(number % size)}" if number % size else words
    if number < 20:
        return ONES.split()[number]
    words = TENS.split()[number // 10 - 2]
    return f"{words} {_in_words(number % 10)}" if number % 10 else words


def _inwords(pen: Pen, spec: InvoiceSpec) -> None:
    """A letterhead in the middle, details lined up at their colons, lines to sign on."""
    extra = random.Random(spec.supplier.tax_id)
    left, right, middle = 42.0, pen.width - 42, pen.width / 2
    name = spec.supplier.name.upper()
    # The address comes on one line. The second half begins with the postcode.
    address = re.split(r"(?<=,) (?=\d{5} )", " ".join(spec.supplier.address), maxsplit=1)
    phone, fax = (f"03-{_digits(extra, 4)} {_digits(extra, 4)}" for _ in range(2))
    company = f"{extra.randrange(1995, 2022)}01{_digits(extra, 6)} ({_digits(extra, 7)}-X)"
    register = f"W10-{extra.randrange(1808, 1813)}-{_digits(extra, 8)}"
    person = extra.choice(("MR. TAN", "MS. LIM", "EN. AZMAN", "PN. SITI", "MR. RAJ"))
    order, delivery = f"PO{_digits(extra, 6)}", f"DO-{_digits(extra, 5)}"
    bank = _grouped(_digits(extra, 12))
    # There is one tax on goods and another one on services.
    tax = "SALES TAX" if spec.tax_rate == 10 else "SERVICE TAX"
    columns = (
        ("NO.", 54, "c"),
        ("DESCRIPTION", 76, "l"),
        ("QTY", 344, "r"),
        ("UOM", 356, "l"),
        ("UNIT PRICE", 462, "r"),
        ("AMOUNT", right - 4, "r"),
    )

    def heading(page: int, pages: int) -> None:
        _put(pen, middle, 50, name, "c", size=17, bold=True, width=right - left)
        _put(pen, middle, 62, f"(Company No. {company})", "c", size=8)
        contact = (
            *address,
            f"Tel : {phone}   Fax : {fax}   E-mail : {_mail('sales', spec.supplier)}",
            f"SST Reg. No. : {register}",
        )
        _below(pen, middle, 75, contact, 11.5, "c", size=9)
        pen.canvas.setLineWidth(1.6)
        pen.canvas.line(left, pen.height - 118, right, pen.height - 118)
        _put(pen, middle, 142, "INVOICE", "c", size=15, bold=True)

        _put(pen, left, 164, "BILL TO :", bold=True)
        if spec.customer:
            _put(pen, left, 178, spec.customer.name.upper(), bold=True, width=290)
            lines = simpleSplit(" ".join(spec.customer.address), pen.font, pen.body, 215)
            y = _below(pen, left, 191, lines, 13)
            _put(pen, left, y + 4, "ATTN : ACCOUNTS DEPARTMENT")
        y = 164.0
        for label, value in (
            ("INVOICE NO.", spec.number),
            ("DATE", spec.issued and spec.day(spec.issued)),
            ("YOUR P/O NO.", order),
            ("OUR D/O NO.", delivery),
            ("TERMS", "30 DAYS"),
            ("DUE DATE", spec.day(spec.due)),
            ("SALESPERSON", person),
            ("PAGE", f"{page} OF {pages}"),
        ):
            _put(pen, 352, y, label)
            _put(pen, 436, y, ":")
            _put(pen, 446, y, value or "", bold=label == "INVOICE NO.")
            y += 13

        pen.rule(left, right, 270)
        pen.y = 282.0
        _cells(pen, columns, _heads(columns), size=9.5, bold=True)
        pen.y = 293.0
        _cells(pen, columns[-2:], ("(RM)", "(RM)"), size=9.5, bold=True)
        pen.rule(left, right, 299)

    pages = _spread([16.0] * len(spec.items), 468, 468, closing=196)
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
        heading(page, len(pages))
        pen.y = 315.0
        for index in lines:
            item = spec.items[index]
            values = (
                str(index + 1),
                item.description,
                str(item.quantity),
                _unit(item.description, MALAYSIA),
                _plain(spec, item.unit_price),
                _plain(spec, item.amount),
            )
            _cells(pen, columns, values)
            pen.y += 16
        if page < len(pages):
            pen.rule(left, right, 780)
            _put(pen, right, 793, "CONTINUED ON NEXT PAGE", "r", size=9)

    pen.rule(left, right, 588)
    y = 603.0
    for label, amount in (("SUB TOTAL", spec.subtotal), (f"{tax} {spec.tax_rate}%", spec.tax)):
        if amount is not None:
            _put(pen, 360, y, label)
            _put(pen, right - 4, y, _plain(spec, amount), "r")
            y += 15
    if spec.total is not None:
        pen.rule(360, right, y - 10)
        _put(pen, 360, y + 3, "TOTAL PAYABLE (RM)", bold=True)
        _put(pen, right - 4, y + 3, _plain(spec, spec.total), "r", bold=True)
        pen.rule(360, right, y + 8)
        pen.rule(360, right, y + 10)
        ringgit, sen = divmod(int(abs(spec.total) * 100), 100)
        words = f"RINGGIT MALAYSIA : {'MINUS ' if spec.total < 0 else ''}{_in_words(ringgit)}"
        words += f" AND SEN {_in_words(sen)} ONLY" if sen else " ONLY"
        _below(pen, left, 603, simpleSplit(words, pen.bold_font, 9, 290), 12, size=9, bold=True)
    notes = (
        "Notes :",
        "1. All cheques should be crossed and made payable to",
        f"    {name}",
        f"    Bank account no. : {bank}",
        "2. Goods sold are neither returnable nor refundable.",
        "3. Interest at 1.5% per month is charged on overdue accounts.",
    )
    _below(pen, left, 670, notes, 11.5, size=9)
    _put(pen, 360, 670, f"for {name}", size=9, width=right - 360)
    pen.rule(left, 190, 782)
    _put(pen, left, 793, "Company's Chop & Signature", size=9)
    _put(pen, middle, 793, "E. & O. E.", "c", size=9)
    pen.rule(360, right, 782)
    _put(pen, 360, 793, "Authorised Signature", size=9)


# --- Canadian online service -------------------------------------------------


def _payonline(pen: Pen, spec: InvoiceSpec) -> None:
    """Little ink: no boxes, thin lines, and the amount to pay in large type."""
    extra = random.Random(spec.supplier.tax_id)
    left, right, bottom = 40.0, pen.width - 40, pen.height - 62
    accent, grey = (0.30, 0.27, 0.80), (0.42, 0.45, 0.50)
    supplier, customer = spec.supplier, spec.customer
    register = f"{_digits(extra, 9)} RT0001"
    phone = f"+1 {extra.choice((416, 604, 647, 780, 902))}-555-0{extra.randrange(100, 200)}"
    # Some provinces have joined their tax to the federal one.
    tax = "GST" if spec.tax_rate == 5 else "HST"
    to_pay = None if spec.total is None else f"{spec.money(spec.total)} due {spec.day(spec.due)}"
    columns = (
        ("Description", left, "l"),
        ("Qty", 330, "r"),
        ("Unit price", 414, "r"),
        ("Tax", 462, "r"),
        ("Amount", right, "r"),
    )

    def foot(page: int, pages: int) -> None:
        pen.canvas.setStrokeGray(0.85)
        pen.rule(left, right, pen.height - 48)
        text = "  ·  ".join(part for part in (spec.number, to_pay) if part)
        _put(pen, left, pen.height - 34, text, size=8, ink=grey)
        _put(pen, right, pen.height - 34, f"Page {page} of {pages}", "r", size=8, ink=grey)

    def heads() -> None:
        _cells(pen, columns, _heads(columns), size=8, ink=grey)
        pen.canvas.setStrokeGray(0.25)
        pen.rule(left, right, pen.y + 7)
        pen.y += 24

    _fill(pen, 0, 0, pen.width, 7, accent)
    _put(pen, left, 60, "Invoice", size=20, bold=True)
    _put(pen, right, 60, supplier.name, "r", size=14, bold=True, width=330, ink=grey)
    y = 86.0
    for label, value in (
        ("Invoice number", spec.number),
        ("Date of issue", spec.issued and spec.day(spec.issued)),
        ("Date due", spec.day(spec.due)),
    ):
        if value:
            _put(pen, left, y, label, bold=label == "Invoice number")
            _put(pen, 134, y, value, bold=label == "Invoice number")
            y += 14
    _put(pen, left, 148, supplier.name, bold=True, width=245)
    contact = (*supplier.address, "Canada", phone, supplier.email, f"GST/HST {register}")
    _below(pen, left, 161, contact, 13)
    if customer:
        _put(pen, 300, 148, "Bill to", bold=True)
        lines = (customer.name, *customer.address, "Canada", customer.email)
        _below(pen, 300, 161, lines, 13, width=right - 300)
    pen.y = 276.0
    if to_pay:
        _put(pen, left, 276, to_pay, size=16, bold=True)
        _put(pen, left, 294, "Pay online", bold=True, ink=accent)
        pen.canvas.setStrokeColorRGB(*accent)
        pen.rule(left, left + pen.canvas.stringWidth("Pay online", pen.bold_font, pen.body), 296)
        pen.y = 316.0
    thanks = "Thanks for your business. Questions about this invoice? Just reply to our email."
    _put(pen, left, pen.y, thanks)

    pen.y += 32
    pages = _spread([24.0] * len(spec.items), bottom - pen.y - 24, bottom - 84, closing=90)
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
            pen.y = 60.0
        foot(page, len(pages))
        heads()
        for item in (spec.items[index] for index in lines):
            values = (
                item.description,
                str(item.quantity),
                spec.money(item.unit_price),
                f"{spec.tax_rate}%",
                spec.money(item.amount),
            )
            _cells(pen, columns, values)
            pen.y += 24

    pen.canvas.setStrokeGray(0.85)
    base = "" if spec.subtotal is None else f" on {spec.money(spec.subtotal)}"
    for label, amount in (
        ("Subtotal", spec.subtotal),
        (f"{tax} ({spec.tax_rate}%{base})", spec.tax),
        ("Total", spec.total),
        ("Amount due", spec.total),
    ):
        if amount is not None:
            pen.rule(306, right, pen.y - 13)
            _put(pen, 306, pen.y, label, bold=label == "Amount due")
            _put(pen, right, pen.y, spec.money(amount), "r", bold=label == "Amount due")
            pen.y += 19


# --- Swiss letter with a payment part ----------------------------------------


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


def _qr_code(pen: Pen, x: float, top: float, text: str) -> None:
    """The code of a Swiss bill: 46 mm wide, with a Swiss cross in its middle."""
    size = 46 * mm
    drawing = Drawing(size, size)
    drawing.add(QrCodeWidget(text, barWidth=size, barHeight=size, barBorder=0, barLevel="M"))
    renderPDF.draw(drawing, pen.canvas, x, pen.height - top - size)
    middle, centre = x + size / 2, top + size / 2
    for width, height, shade in (
        (7.0, 7.0, WHITE),
        (6.0, 6.0, BLACK),
        (1.2, 3.9, WHITE),
        (3.9, 1.2, WHITE),
    ):
        across, down = width * mm / 2, height * mm / 2
        _fill(pen, middle - across, centre - down, middle + across, centre + down, shade)


def _to_fill_in(pen: Pen, x: float, top: float, width: float, height: float) -> None:
    """The four corners of a space that is filled in by hand."""
    pen.canvas.setLineWidth(0.75)
    for across, inward in ((x, 1), (x + width, -1)):
        for down, downward in ((top, 1), (top + height, -1)):
            y = pen.height - down
            pen.canvas.line(across, y, across + inward * 3 * mm, y)
            pen.canvas.line(across, y, across, y - downward * 3 * mm)


def _payment_part(pen: Pen, spec: InvoiceSpec, account: str, reference: str, message: str) -> None:
    """The lowest 105 mm of the page: a receipt, and the part that a bank reads."""
    top = pen.height - 105 * mm
    # Here the thousands are set apart by a space.
    amount = None if spec.total is None else f"{spec.total:,.2f}".replace(",", " ")

    def coded(party: Party | None) -> tuple[str, ...]:
        if not party:
            return ("",) * 7
        street, town = party.address
        return "S", party.name, *street.rsplit(" ", 1), *town.split(" ", 1), "CH"

    pen.canvas.setDash(3, 2)
    pen.rule(0, pen.width, top)
    pen.canvas.line(62 * mm, 0, 62 * mm, 105 * mm)
    pen.canvas.setDash()
    pen.canvas.setFont("ZapfDingbats", 11)
    pen.canvas.drawString(14, pen.height - top - 4, "✂")

    _put(pen, 5 * mm, top + 8 * mm, "Empfangsschein", size=11, bold=True)
    _put(pen, 57 * mm, top + 86 * mm, "Annahmestelle", "r", size=6, bold=True)
    _put(pen, 67 * mm, top + 8 * mm, "Zahlteil", size=11, bold=True)
    code = (
        *("SPC", "0200", "1", account.replace(" ", "")),
        *coded(spec.supplier),
        *coded(None),
        *("" if spec.total is None else f"{spec.total:.2f}", spec.currency),
        *coded(spec.customer),
        *("QRR", reference.replace(" ", ""), message, "EPD"),
    )
    _qr_code(pen, 67 * mm, top + 17 * mm, printable("\n".join(code)))

    # The receipt comes first, in smaller type, and then the part for the bank.
    for x, first, width, amount_x, size in ((5, 14, 52, 5, 8), (118, 8, 87, 67, 10)):
        y = top + first * mm
        sections = [
            ("Konto / Zahlbar an", (account, spec.supplier.name, *spec.supplier.address)),
            ("Referenz", (reference,)),
        ]
        if message and size == 10:
            sections.append(("Zusätzliche Informationen", (message,)))
        if spec.customer:
            sections.append(("Zahlbar durch", (spec.customer.name, *spec.customer.address)))
        else:
            sections.append(("Zahlbar durch (Name/Adresse)", ()))
        for heading, lines in sections:
            _put(pen, x * mm, y, heading, size=size - 2, bold=True)
            y = _below(pen, x * mm, y + size + 1, lines, size + 1, size=size, width=width * mm)
            y += size - 1
        if not spec.customer:
            _to_fill_in(pen, x * mm, y - size - 3, min(width, 65) * mm, 2.5 * size * mm)

        y = top + 69 * mm
        for place, heading, value in (
            (amount_x * mm, "Währung", spec.currency),
            ((amount_x + 1.6 * size) * mm, "Betrag", amount),
        ):
            _put(pen, place, y, heading, size=size - 2, bold=True)
            if value:
                _put(pen, place, y + size + 3, value, size=size)
            else:
                _to_fill_in(pen, place, y + 5, 3.4 * size * mm, 1.3 * size * mm)


def _zahlteil(pen: Pen, spec: InvoiceSpec) -> None:
    """The recipient on the right, as Swiss envelopes have their window there."""
    extra = random.Random(spec.supplier.tax_id)
    left, right, red = 57.0, pen.width - 48, (0.70, 0.11, 0.13)
    supplier, customer = spec.supplier, spec.customer
    phone = f"0{extra.choice((31, 41, 44, 52, 61, 71))} 555 {_digits(extra, 2)} {_digits(extra, 2)}"
    vat_number = f"CHE-{'.'.join(_digits(extra, 3) for _ in range(3))} MWST"
    account = _grouped(f"CH{_digits(extra, 2)}3{_digits(extra, 16)}")
    reference = f"{_digits(extra, 2)} {_grouped(_digits(extra, 25), 5)}"
    client, order = _digits(extra, 5), _digits(extra, 6)
    delivered = _before(spec, extra.randint(2, 8))
    title = f"Rechnung Nr. {spec.number}" if spec.number else "Rechnung"
    columns = (
        ("Pos.", left, "l"),
        ("Menge", 116, "r"),
        ("Einheit", 124, "l"),
        ("Bezeichnung", 166, "l"),
        ("Preis CHF", 452, "r"),
        ("Total CHF", right, "r"),
    )

    def money(value: Decimal) -> str:
        return spec.money(value, symbol=False).replace(",", "'")

    def heads() -> None:
        _cells(pen, columns, _heads(columns), size=8.5, bold=True)
        pen.rule(left, right, pen.y + 5)
        pen.y += 19

    def carry(amount: Decimal) -> None:
        _put(pen, 166, pen.y, "Übertrag")
        _put(pen, right, pen.y, money(amount), "r")
        pen.y += 15.5

    _fill(pen, left, 34, left + 5, 74, red)
    _put(pen, left + 13, 46, supplier.name, size=15, bold=True, width=300)
    contact = (", ".join(supplier.address), f"Telefon {phone}, {_mail('info', supplier)}")
    _below(pen, left + 13, 60, contact, 11.5, size=8.5)
    if customer:
        lines = (customer.name, *customer.address)
        _below(pen, 335, 134, lines, 13, size=10, width=right - 335)
    y = 134.0
    for label, value in (
        ("Datum", spec.issued and spec.day(spec.issued)),
        ("Zahlbar bis", spec.day(spec.due)),
        ("Lieferdatum", spec.day(delivered)),
        ("Kunden-Nr.", customer and client),
        ("Ihre Bestellung", order),
        ("MWST-Nr.", vat_number),
    ):
        if value:
            _put(pen, left, y, label, size=8.5)
            _put(pen, 134, y, value, size=8.5)
            y += 12
    _put(pen, left, 228, title, size=14, bold=True)
    thanks = "Besten Dank für Ihren Auftrag. Wir erlauben uns, wie folgt Rechnung zu stellen:"
    _put(pen, left, 246, thanks)

    pen.y = 270.0
    pages = _spread([15.5] * len(spec.items), 496, 690, closing=105 * mm + 56)
    carried = Decimal(0)
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
            _put(pen, right, 38, f"{title}, Seite {page}", "r", size=8.5)
            pen.y = 60.0
        heads()
        if page > 1:
            carry(carried)
        for index in lines:
            item = spec.items[index]
            values = (
                str(index + 1),
                str(item.quantity),
                _unit(item.description, SWITZERLAND),
                item.description,
                money(item.unit_price),
                money(item.amount),
            )
            _cells(pen, columns, values)
            pen.y += 15.5
            carried += item.amount
        pen.rule(left, right, pen.y - 9)
        pen.y += 4
        if page < len(pages):
            carry(carried)

    for label, amount in (
        ("Total exkl. MWST", spec.subtotal),
        (f"MWST {spec.tax_rate} %", spec.tax),
    ):
        if amount is not None:
            _put(pen, 452, pen.y, label, "r")
            _put(pen, right, pen.y, money(amount), "r")
            pen.y += 14.5
    if spec.total is not None:
        _put(pen, 452, pen.y, "Total inkl. MWST", "r", bold=True)
        _put(pen, 462, pen.y, spec.currency, bold=True)
        _put(pen, right, pen.y, money(spec.total), "r", bold=True)
        pen.y += 14.5
    _put(pen, left, pen.y + 10, "Zahlungskonditionen: 30 Tage netto, ohne Abzug.")
    _below(pen, left, pen.y + 30, ("Freundliche Grüsse", supplier.name), 13)
    message = title if spec.number else ""
    if message and spec.issued:
        message += f" vom {spec.day(spec.issued)}"
    _payment_part(pen, spec, account, reference, message)


# --- Italian printed form ----------------------------------------------------


def _castelletto(pen: Pen, spec: InvoiceSpec) -> None:
    """The form has small headings inside its cells. The values are typed under them."""
    extra = random.Random(spec.supplier.tax_id)
    form = Pen(pen.canvas, (pen.width, pen.height), "Helvetica", 6.5)
    left, right = 28.0, pen.width - 28
    supplier, customer = spec.supplier, spec.customer
    street, town = supplier.address
    phone = f"0{_digits(extra, 2)} {_digits(extra, 6)}"
    capital = extra.choice(("10.000,00", "50.000,00", "100.000,00"))
    # The province stands in brackets behind the town.
    company = f"R.E.A. {town[-3:-1]}-{_digits(extra, 6)} - Cap. Soc. € {capital} i.v."
    tax_number, customer_number = (f"0{_digits(extra, 10)}" for _ in range(2))
    check = f"{_digits(extra, 2)}{extra.choice('ABCDEFGHKLMNPQRSTUVWXYZ')}"
    iban = _grouped(f"IT{check}0{_digits(extra, 4)}0{_digits(extra, 4)}000{_digits(extra, 9)}")
    client, order, note = _digits(extra, 5), extra.randrange(20, 900), extra.randrange(100, 3000)
    ordered, sent = _before(spec, extra.randint(12, 25)), _before(spec, extra.randint(1, 9))
    parcels, weight = extra.randint(1, 9), f"{extra.randrange(20, 900) / 10:.1f}".replace(".", ",")
    columns = (
        ("CODICE", 32, "l"),
        ("DESCRIZIONE", 91, "l"),
        ("U.M.", 224, "c"),
        ("QUANTITÀ", 278, "r"),
        ("PREZZO UNIT.", 340, "r"),
        ("SC. %", 370, "r"),
        ("PREZZO NETTO", 432, "r"),
        ("IMPORTO", 511, "r"),
        ("C. IVA", 541, "c"),
    )

    def cell(
        x0: float, top: float, x1: float, label: str, value: str = "", side: str = "l", **style
    ) -> None:
        """A heading in the corner of its cell, and the value typed below it."""
        bottom = top + style.pop("height", 25)
        _frame(pen, x0, top, x1, bottom)
        _put(form, x0 + 3, top + 7.5, label)
        x = x0 + 4 if side == "l" else x1 - 4
        _put(pen, x, bottom - 5, value, side, width=x1 - x0 - 8, **style)

    def printed(page: int, pages: int) -> None:
        """What is the same on every page: everything but the lines and the totals."""
        _put(form, left, 50, supplier.name, size=16, bold=True, width=262)
        lines = (
            street,
            town.replace(",", ""),
            f"Tel. {phone} - {_mail('amministrazione', supplier)}",
            f"Cod. Fisc. e Part. IVA {tax_number}",
            company,
        )
        _below(form, left, 64, lines, 11, size=8, width=262)
        _frame(pen, 306, 36, right, 112)
        _put(form, 311, 47, "Spett.le", size=8)
        if customer:
            _put(pen, 318, 62, customer.name, size=10, bold=True, width=right - 324)
            address = (customer.address[0], customer.address[1].replace(",", ""))
            _below(pen, 318, 76, (*address, f"P.IVA {customer_number}"), 12, width=right - 324)
        cell(left, 120, 130, "TIPO DOCUMENTO", "FATTURA", bold=True)
        cell(130, 120, 232, "NUMERO", spec.number or "", bold=True)
        cell(232, 120, 330, "DATA", spec.day(spec.issued) if spec.issued else "", bold=True)
        cell(330, 120, 410, "COD. CLIENTE", client if customer else "")
        cell(410, 120, 500, "VALUTA", spec.currency)
        cell(500, 120, right, "PAGINA", f"{page}/{pages}")
        cell(left, 145, 232, "CONDIZIONI DI PAGAMENTO", "BONIFICO 30 GG DATA FATTURA")
        cell(232, 145, right, "COORDINATE BANCARIE (IBAN)", iban)
        _frame(pen, left, 178, right, 630)
        pen.rule(left, right, 192)
        _upright(pen, (86, 214, 234, 282, 344, 374, 436, 515), 178, 630)
        form.y = 187.5
        _cells(form, columns, _heads(columns))
        for x0, x1, label, value in (
            (left, 130, "CAUSALE DEL TRASPORTO", "VENDITA"),
            (130, 220, "PORTO", "FRANCO"),
            (220, 340, "ASPETTO ESTERIORE DEI BENI", "SCATOLE"),
            (340, 400, "N. COLLI", str(parcels)),
            (400, 470, "PESO KG", weight),
            (470, right, "TRASPORTO A CURA DEL", "MITTENTE"),
        ):
            cell(x0, 730, x1, label, value)
        notice = (
            "Copia di cortesia della fattura elettronica trasmessa al Sistema di Interscambio, "
            "priva di valore ai fini fiscali. L'originale è disponibile nella Sua area riservata "
            "del sito dell'Agenzia delle Entrate. Contributo CONAI assolto ove dovuto. In caso di "
            "ritardato pagamento saranno addebitati gli interessi di mora (D.Lgs. 231/2002)."
        )
        _below(form, left, 768, simpleSplit(notice, form.font, 7.5, right - left), 9.5, size=7.5)

    # Long descriptions go on in the next line of the typewriter.
    typed = [simpleSplit(item.description, pen.font, pen.body, 121) for item in spec.items]
    pages = _spread([12.0 * len(lines) for lines in typed], 390, 416)
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
        printed(page, len(pages))
        pen.y = 206.0
        if page == 1:
            references = (
                f"Ordine {order} del {spec.day(ordered)}",
                f"DDT n. {note} del {spec.day(sent)}",
            )
            pen.y = 6 + _below(pen, 91, 206, references, 10, size=7.5)
        for index in lines:
            item = spec.items[index]
            values = (
                f"{item.description[:3].upper()}.{_article(item.description, 5)}",
                typed[index][0],
                _unit(item.description, ITALY),
                f"{item.quantity:.2f}".replace(".", ","),
                _plain(spec, item.unit_price),
                "",
                _plain(spec, item.unit_price),
                _plain(spec, item.amount),
                str(spec.tax_rate),
            )
            _cells(pen, columns, values)
            pen.y = _below(pen, 91, pen.y + 12, typed[index][1:], 12)

        # Only the last page has totals. The others say that the invoice goes on.
        last = page == len(pages)
        base, tax, total = (
            _plain(spec, amount if last else None)
            for amount in (spec.subtotal, spec.tax, spec.total)
        )
        cell(left, 638, 90, "ALIQUOTA", f"{spec.tax_rate}%" if tax else "")
        cell(90, 638, 190, "IMPONIBILE", base, "r")
        cell(190, 638, 290, "IMPOSTA", tax, "r")
        cell(290, 638, 390, "TOTALE MERCE", base, "r")
        cell(390, 638, 478, "SPESE TRASPORTO")
        cell(478, 638, right, "SPESE INCASSO")
        due = f"{spec.day(spec.due)}   {total}" if last else ""
        cell(left, 671, 190, "SCADENZE", due, height=51)
        cell(190, 671, 290, "TOTALE IMPONIBILE", base, "r", height=51)
        cell(290, 671, 390, "TOTALE IVA", tax, "r", height=51)
        final = f"€ {total}" if total else "" if last else "SEGUE"
        cell(390, 671, right, "TOTALE FATTURA", final, "r", height=51, size=13, bold=True)


# --- Dutch web shop ----------------------------------------------------------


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


def _dutch(party: Party) -> tuple[str, str]:
    """The postcode and the town come on two lines and belong on one."""
    street, *town = party.address
    return street, "  ".join(town)


def _kopbalk(pen: Pen, spec: InvoiceSpec) -> None:
    """The supplier's name in a band at the top, its address and numbers in one below."""
    extra = random.Random(spec.supplier.tax_id)
    left, right, bottom = 48.0, pen.width - 48, pen.height - 92
    blue, orange, pale = (0.09, 0.25, 0.42), (0.88, 0.43, 0.10), (0.94, 0.96, 0.98)
    supplier, customer = spec.supplier, spec.customer
    phone = f"0{extra.choice((10, 20, 30, 40, 50, 73))} {_digits(extra, 3)} {_digits(extra, 4)}"
    chamber, vat_number = _digits(extra, 8), f"NL{_digits(extra, 9)}B01"
    bank = extra.choice(("ABNA", "INGB", "RABO"))
    iban = _grouped(f"NL{_digits(extra, 2)}{bank}0{_digits(extra, 9)}")
    client, order = _digits(extra, 6), _digits(extra, 7)
    ordered = _before(spec, extra.randint(1, 5))
    columns = (
        ("Aantal", 84, "r"),
        ("Omschrijving", 104, "l"),
        ("Artikelnr.", 292, "l"),
        ("Stuksprijs", 420, "r"),
        ("Btw", 456, "r"),
        ("Bedrag", right - 8, "r"),
    )

    def money(value: Decimal) -> str:
        return f"€ {spec.money(value, symbol=False)}"

    def day(value: date) -> str:
        text = spec.day(value)
        return text.lstrip("0") if " " in text else text

    def bands(page: int, pages: int) -> None:
        _fill(pen, 0, 0, pen.width, 72, blue)
        _fill(pen, 0, 72, pen.width, 76, orange)
        _put(pen, left, 45, supplier.name, size=20, bold=True, width=right - left, ink=WHITE)
        _fill(pen, 0, pen.height - 66, pen.width, pen.height, blue)
        for x, width, lines in (
            (left, 180, (supplier.name, *_dutch(supplier))),
            (236, 160, (f"Tel. {phone}", _mail("administratie", supplier))),
            (404, 143, (f"KvK {chamber}", f"Btw-id {vat_number}", iban)),
        ):
            _below(pen, x, pen.height - 44, lines, 11.5, size=8, width=width, ink=WHITE)
        if pages > 1:
            _put(pen, right, pen.height - 76, f"Pagina {page} van {pages}", "r", size=8)

    def heads() -> None:
        _fill(pen, left, pen.y - 13, right, pen.y + 7, blue)
        _cells(pen, columns, _heads(columns), size=9, bold=True, ink=WHITE)
        pen.y += 22

    pages = _spread([18.0] * len(spec.items), bottom - 326, bottom - 132, closing=150)
    bands(1, len(pages))
    _put(pen, left, 118, "Factuur", size=24, bold=True, ink=blue)
    if customer:
        lines = (customer.name, "T.a.v. de crediteurenadministratie", *_dutch(customer))
        _below(pen, left, 150, lines, 13.5, size=10, width=280)
    _fill(pen, left, 218, right, 272, pale)
    details = (
        (("Factuurnummer", spec.number), ("Klantnummer", customer and client)),
        (("Factuurdatum", spec.issued and day(spec.issued)), ("Bestelnummer", order)),
        (("Vervaldatum", day(spec.due)), ("Besteldatum", day(ordered))),
    )
    for row, pairs in enumerate(details):
        for x, (label, value) in zip((left + 8, 300), pairs, strict=True):
            if value:
                _put(pen, x, 233 + 15 * row, f"{label}:")
                _put(pen, x + 86, 233 + 15 * row, value, bold=label == "Factuurnummer")
    pen.y = 304.0
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
            bands(page, len(pages))
            pen.y = 110.0
        heads()
        for row, item in enumerate(spec.items[index] for index in lines):
            if row % 2:
                _fill(pen, left, pen.y - 12.5, right, pen.y + 5.5, pale)
            values = (
                str(item.quantity),
                item.description,
                _article(item.description, 6),
                money(item.unit_price),
                f"{spec.tax_rate}%",
                money(item.amount),
            )
            _cells(pen, columns, values)
            pen.y += 18

    pen.y += 8
    base = "" if spec.subtotal is None else f" over {money(spec.subtotal - spec.discount)}"
    for label, amount in (
        ("Subtotaal", spec.subtotal),
        ("Korting", -spec.discount or None),
        ("Verzendkosten", spec.shipping or None),
        (f"Btw {spec.tax_rate}%{base}", spec.tax),
    ):
        if amount is not None:
            _put(pen, 300, pen.y, label)
            _put(pen, right - 8, pen.y, money(amount), "r")
            pen.y += 16
    request = "Wij verzoeken u vriendelijk het verschuldigde bedrag"
    if spec.total is not None:
        request += f" van {money(spec.total)}"
        _fill(pen, 292, pen.y - 10, right, pen.y + 12, orange)
        _put(pen, 300, pen.y + 5, "Totaal te betalen", size=11, bold=True, ink=WHITE)
        _put(pen, right - 8, pen.y + 5, money(spec.total), "r", size=11, bold=True, ink=WHITE)
        pen.y += 22
    request += f" uiterlijk {day(spec.due)} over te maken op rekening {iban}"
    request += f" ten name van {supplier.name}"
    if spec.number:
        request += f", onder vermelding van factuurnummer {spec.number}"
    lines = simpleSplit(f"{request}.", pen.font, 9, right - left)
    _below(pen, left, pen.y + 22, lines, 12.5, size=9)


UNSEEN: dict[str, Layout] = {
    "carriage": Layout(
        title="Irish wholesaler's form, with a VAT analysis",
        draw=_carriage,
        size=A4,
        font="Helvetica",
        body=9,
        locale=Locale("en_IE", "EUR", "€", False, ("%d/%m/%Y", "%d-%b-%Y"), ("23", "13.5")),
        adjustable=True,
    ),
    "inwords": Layout(
        title="Malaysian, with the total in words",
        draw=_inwords,
        size=A4,
        font="Times-Roman",
        body=10,
        locale=Locale("en_MS", "MYR", "RM", False, ("%d/%m/%Y", "%d %b %Y"), ("8", "10")),
    ),
    "payonline": Layout(
        title="Canadian online service, with a link to pay",
        draw=_payonline,
        size=LETTER,
        font="Helvetica",
        body=9.5,
        locale=Locale("en_CA", "CAD", "CA$", False, ("%B %d, %Y", "%Y-%m-%d"), ("13", "5")),
    ),
    "qrrechnung": Layout(
        title="Swiss, in German, with a QR payment slip",
        draw=_zahlteil,
        size=A4,
        font="Helvetica",
        body=9.5,
        locale=Locale(
            "de_CH", "CHF", "CHF", False, ("%d.%m.%Y", "%d. %B %Y"), ("8.1", "2.6"), GERMAN_MONTHS
        ),
    ),
    "castelletto": Layout(
        title="Italian, typed into a printed form",
        draw=_castelletto,
        size=A4,
        font="Courier",
        body=9,
        locale=Locale("it_IT", "EUR", "€", True, ("%d/%m/%Y",), ("22", "10")),
    ),
    "kopbalk": Layout(
        title="Dutch web shop, with coloured bands",
        draw=_kopbalk,
        size=A4,
        font="Helvetica",
        body=9.5,
        locale=Locale(
            "nl_NL", "EUR", "€", True, ("%d-%m-%Y", "%d %B %Y"), ("21", "9"), DUTCH_MONTHS
        ),
        adjustable=True,
    ),
}
