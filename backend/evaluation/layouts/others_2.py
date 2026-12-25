"""Six invoice layouts in English that imitate what ordinary suppliers in six countries send.

They are those of an Irish freight forwarder, an American software company that bills online,
an electrician in New Zealand, an Indian dealer with the usual accounting program, a South
African wholesaler with printed forms, and a Canadian engineering office that bills its hours.

All values are printed as the spec gives them, and what the spec leaves out stays off the
page. Order numbers, bank accounts and the like are made up, always the same ones for the
same supplier.
"""

from __future__ import annotations

import random
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
from string import ascii_uppercase

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4, LETTER

from evaluation.drawing import Layout, Locale, Pen, printable
from evaluation.invoices import CENT, InvoiceSpec, Party

# --- Helpers -----------------------------------------------------------------

Colour = tuple[float, float, float]
BLACK: Colour = (0, 0, 0)
GREY: Colour = (0.42, 0.42, 0.42)
WHITE: Colour = (1, 1, 1)

Column = tuple[str, float, str]
"""Its heading, its place, and whether text begins, ends or has its middle there."""

ARTICLES = {  # unit of sale, and the code in the Indian tax tariff
    "Copier paper A4, 80 gsm": ("box", "4802"),
    "Toner cartridge, black": ("each", "8443"),
    "Ergonomic desk chair": ("each", "9401"),
    "Network switch, 24 port": ("each", "8517"),
    "Consulting services": ("hour", "998311"),
    "Annual software licence": ("year", "997331"),
    "Stainless steel bolts M8": ("each", "7318"),
    "Packing tape, 50 m": ("roll", "3919"),
    "LED panel light": ("each", "9405"),
    "Safety gloves, pair": ("pair", "6116"),
    "Hydraulic hose assembly": ("each", "4009"),
    "Site survey": ("visit", "998341"),
    "Cloud hosting, monthly": ("month", "998315"),
    "Printed brochures": ("each", "4911"),
    "Coffee beans, 1 kg": ("bag", "0901"),
    "Laptop docking station": ("each", "8471"),
    "Freight handling": ("load", "996719"),
    "Industrial shelving unit": ("each", "9403"),
    "Cleaning supplies": ("set", "3402"),
    "Translation, per page": ("page", "998395"),
}


def _article(description: str) -> tuple[str, str]:
    return ARTICLES.get(description, ("each", "9999"))


def _put(
    pen: Pen,
    x: float,
    y: float,
    value: str | None,
    width: float = 0,
    *,
    size: float = 0,
    bold: bool = False,
    align: str = "left",
    colour: Colour = BLACK,
) -> None:
    """Print one line, if there is any, in smaller type if it is wider than ``width``."""
    if not value:
        return
    size = size or pen.body
    needed = pen.canvas.stringWidth(printable(value), pen.bold_font if bold else pen.font, size)
    if 0 < width < needed:
        size, needed = size * width / needed, width
    start = {"left": x, "centre": x - needed / 2, "right": x - needed}[align]
    pen.canvas.setFillColorRGB(*colour)
    pen.text(start, value, y=y, size=size, bold=bold)
    pen.canvas.setFillColorRGB(*BLACK)


def _stack(
    pen: Pen, x: float, y: float, lines: Iterable[str], leading: float, width: float = 0, **style
) -> float:
    """Print lines below each other. Returns the place of the next one."""
    for line in lines:
        _put(pen, x, y, line, width, **style)
        y += leading
    return y


def _row(
    pen: Pen,
    y: float,
    columns: Sequence[Column],
    values: Sequence[str | None] = (),
    **style,
) -> None:
    """Print a row of a table, or its headings if there are no values."""
    values = values or [heading for heading, _, _ in columns]
    for (_, x, align), value in zip(columns, values, strict=True):
        _put(pen, x, y, value, align=align, **style)


def _area(pen: Pen, x0: float, y0: float, x1: float, y1: float, colour: Colour) -> None:
    pen.canvas.setFillColorRGB(*colour)
    pen.canvas.rect(x0, pen.height - y1, x1 - x0, y1 - y0, stroke=0, fill=1)
    pen.canvas.setFillColorRGB(*BLACK)


def _frame(pen: Pen, x0: float, y0: float, x1: float, y1: float, radius: float = 0) -> None:
    pen.canvas.setLineWidth(0.5)
    pen.canvas.roundRect(x0, pen.height - y1, x1 - x0, y1 - y0, radius)


def _uprights(pen: Pen, places: Iterable[float], y0: float, y1: float) -> None:
    pen.canvas.setLineWidth(0.5)
    for x in places:
        pen.canvas.line(x, pen.height - y0, x, pen.height - y1)


def _cells(
    pen: Pen,
    y: float,
    height: float,
    edges: Sequence[float],
    cells: Mapping[str, str | None],
    *,
    form: Pen | None = None,
    size: float = 6,
    colour: Colour = GREY,
    bold: bool = False,
) -> None:
    """A row of ruled boxes, each with a small heading and what is filled in below it."""
    for (x0, x1), (heading, value) in zip(pairwise(edges), cells.items(), strict=True):
        _frame(pen, x0, y, x1, y + height)
        _put(form or pen, x0 + 4, y + size + 2.5, heading, size=size, colour=colour)
        _put(pen, x0 + 4, y + height - 6, value, x1 - x0 - 8, bold=bold)


def _sheets(heights: Sequence[float], first: float, later: float, closing: float) -> list[range]:
    """Which lines go on which page, given the room on the first and on the later ones.

    What closes the invoice stays on one page with the last line.
    """
    sheets: list[range] = []
    start, used = 0, 0.0
    for index, height in enumerate(heights):
        room = later if sheets else first
        if index == len(heights) - 1:
            room -= closing
        if index > start and used + height > room:
            sheets.append(range(start, index))
            start, used = index, 0.0
        used += height
    return [*sheets, range(start, len(heights))]


def _day(spec: InvoiceSpec, value: date) -> str:
    """A date with the month in words has no zero before the day, as in 5 March."""
    text = spec.day(value)
    return re.sub(r"\b0(?=\d\b)", "", text) if re.search("[A-Za-z]", text) else text


def _start(spec: InvoiceSpec) -> date:
    """The day of the invoice, to count other dates from. It may be left out itself."""
    return spec.issued or spec.due - timedelta(days=30)


def _plain(spec: InvoiceSpec, value: Decimal | None) -> str | None:
    """An amount without the currency."""
    return None if value is None else spec.money(value, symbol=False)


def _digits(source: random.Random, count: int) -> str:
    return str(source.randrange(10 ** (count - 1), 10**count))


# --- Irish freight forwarder -------------------------------------------------

VOYAGES = (  # who sent the goods, from where, on which ship, and how many days it took
    ("Jinhai Trading Co Ltd", "Ningbo, China", "Atlantic Heron / 612W", 36),
    ("Delta Techniek B.V.", "Rotterdam, Netherlands", "Celtic Trader / 118", 2),
    ("Porto Leste Lda", "Leixões, Portugal", "Biscay Star / 047N", 4),
    ("Lakeshore Supply Corp", "Newark, United States", "Northern Gannet / 031E", 9),
)
COUNTIES = ("Cork", "Dublin", "Galway", "Kildare", "Louth", "Meath", "Waterford", "Wicklow")


def _freight(pen: Pen, spec: InvoiceSpec) -> None:
    """The shipment in a grid of small cells, then the charges, then the VAT by code."""
    extra = random.Random(spec.supplier.tax_id)
    left, middle, right = 36.0, 297.0, pen.width - 36
    navy, mist, steel = (0.1, 0.2, 0.37), (0.89, 0.92, 0.95), (0.65, 0.7, 0.78)
    vat_code = "S" if spec.tax else None
    counties = extra.choices(COUNTIES, k=2)
    tax_numbers = [f"IE{_digits(extra, 7)}{extra.choice('DFHKLNPT')}H" for _ in range(2)]
    phone, registered = f"+353 20 91{_digits(extra, 5)}", _digits(extra, 6)
    account = " ".join(_digits(extra, count) for count in (4, 4, 4, 2))
    iban = f"IE{_digits(extra, 2)} HBCK {account}"
    columns = (
        ("DESCRIPTION", left + 4, "left"),
        ("QTY", 330, "right"),
        ("UNIT", 338, "left"),
        ("RATE", 415, "right"),
        ("VAT" if spec.tax else "", 446, "centre"),
        (f"CHARGES IN {spec.currency}", right - 4, "right"),
    )

    def address(party: Party, county: str) -> tuple[str, ...]:
        """Street, Eircode and town come in one line."""
        found = re.fullmatch(r"(.+?) ([A-Z]\d\d) ?([A-Z\d]{4}) (.+)", party.address[0])
        if not found:
            return party.address
        street, area, rest, town = found.groups()
        return street, f"{town}, Co. {county}", f"{area} {rest}"

    def band(y: float, title: str) -> None:
        _area(pen, left, y, right, y + 14, mist)
        _put(pen, left + 4, y + 10, title, size=7.5, bold=True, colour=navy)

    def letterhead(page: int, pages: int) -> None:
        # Two slanted stripes for a logo.
        for x, colour in ((left, navy), (left + 13, (0.35, 0.6, 0.8))):
            stripe = pen.canvas.beginPath()
            stripe.moveTo(x, pen.height - 62)
            for dx, y in ((10, 62), (22, 36), (12, 36)):
                stripe.lineTo(x + dx, pen.height - y)
            pen.canvas.setFillColorRGB(*colour)
            pen.canvas.drawPath(stripe, stroke=0, fill=1)
        _put(pen, 80, 50, spec.supplier.name, 290, size=15, bold=True, colour=navy)
        _put(pen, 80, 62, "Sea, air and road freight. Customs clearance. Storage.", size=7.5)
        contact = (phone, spec.supplier.email, f"VAT No. {tax_numbers[0]}")
        lines = (*address(spec.supplier, counties[0]), *contact)
        _stack(pen, right, 38, lines, 9.5, size=7.5, align="right")
        _area(pen, left, 100, right, 119, navy)
        _put(pen, left + 6, 113.5, "INVOICE", size=12, bold=True, colour=WHITE)
        _put(pen, right - 6, 113, f"Page {page} of {pages}", align="right", colour=WHITE)

    def shipment() -> None:
        code = receiver = None
        _put(pen, left, 136.5, "BILL TO", size=6, colour=GREY)
        if spec.customer:
            name, lines = spec.customer.name, address(spec.customer, counties[1])
            code, receiver = re.sub("[^A-Z]", "", name.upper())[:6], f"{name}, {lines[1]}"
            _put(pen, left, 149, name.upper(), 255, size=9.5, bold=True)
            y = _stack(pen, left, 161, [line.upper() for line in lines], 11, 255)
            _put(pen, left, y, f"VAT No. {tax_numbers[1]}")
        issued = spec.day(spec.issued) if spec.issued else None
        facts: Sequence[Mapping[str, str | None]] = (
            {"INVOICE NUMBER": spec.number, "INVOICE DATE": issued},
            {"CUSTOMER ID": code, "DUE DATE": spec.day(spec.due)},
            {"SHIPMENT": f"S00{_digits(extra, 6)}", "TERMS": "30 days from invoice date"},
        )
        for row, cells in enumerate(facts):
            _cells(pen, 128 + 26 * row, 26, (306, 432, right), cells)

        sender, origin, ship, days = extra.choice(VOYAGES)
        arrived = _start(spec) - timedelta(days=extra.randint(2, 8))
        volume = Decimal(extra.randrange(600, 28000)) / 1000
        band(215, "SHIPMENT DETAILS")
        _cells(pen, 229, 26, (left, middle, right), {"CONSIGNOR": sender, "CONSIGNEE": receiver})
        details = (
            {
                "VESSEL / VOYAGE": ship,
                "MASTER BILL": f"OOB{_digits(extra, 7)}",
                "HOUSE BILL": f"DUB{_digits(extra, 6)}",
                "CONTAINER": f"TGBU {_digits(extra, 6)}-{extra.randrange(10)}",
            },
            {
                "PORT OF LOADING": origin,
                "ETD": spec.day(arrived - timedelta(days=days)),
                "PORT OF DISCHARGE": "Dublin, Ireland",
                "ETA": spec.day(arrived),
            },
            {
                "ORDER NUMBERS": f"PO {_digits(extra, 6)}",
                "PACKAGES": f"{extra.randrange(2, 24)} PLT",
                "GROSS WEIGHT": f"{extra.randrange(180, 9000):,}.000 KG",
                "VOLUME": f"{volume:.3f} M3",
            },
        )
        for row, cells in enumerate(details):
            _cells(pen, 255 + 26 * row, 26, (left, 176, middle, 428, right), cells)

    sheets = _sheets([15.0] * len(spec.items), 430, 640, closing=200)
    for page, lines in enumerate(sheets, 1):
        if page > 1:
            pen.next_page()
        pen.canvas.setStrokeColorRGB(*steel)
        letterhead(page, len(sheets))
        if page == 1:
            shipment()
        elif spec.number:
            _put(pen, left, 136, f"Invoice number {spec.number}, continued")
        pen.y = 354.0 if page == 1 else 154.0
        band(pen.y - 10, "")
        _row(pen, pen.y, columns, size=7.5, bold=True, colour=navy)
        pen.y += 17
        for item in (spec.items[index] for index in lines):
            values = (
                item.description,
                str(item.quantity),
                _article(item.description)[0].upper(),
                _plain(spec, item.unit_price),
                vat_code,
                _plain(spec, item.amount),
            )
            _row(pen, pen.y, columns, values)
            pen.y += 15
        if page < len(sheets):
            _put(pen, right - 4, 804, f"Continued on page {page + 1}", align="right")

    pen.rule(left, right, pen.y - 8)
    y = pen.y + 5
    if spec.tax:
        for x, heading, value in (
            (40, "VAT CODE", vat_code),
            (110, "RATE", f"{spec.tax_rate:.2f}%"),
            (170, f"NET {spec.currency}", _plain(spec, spec.subtotal)),
            (240, f"VAT {spec.currency}", _plain(spec, spec.tax)),
        ):
            _put(pen, x, y, heading, size=6, colour=GREY)
            _put(pen, x, y + 12, value, size=8)
    for label, amount in (("SUBTOTAL", spec.subtotal), ("ADD VAT", spec.tax)):
        if amount is not None:
            _put(pen, 380, y, label)
            _put(pen, right - 4, y, _plain(spec, amount), align="right")
            y += 14
    if spec.total is not None:
        _area(pen, 372, y - 8, right, y + 11, navy)
        total = (f"TOTAL {spec.currency}", spec.money(spec.total))
        ends = (("", 380, "left"), ("", right - 4, "right"))
        _row(pen, y + 5, ends, total, size=10.5, bold=True, colour=WHITE)

    band(699, "TRANSFER FUNDS TO")
    bank = "Harbour Bank, College Green, Dublin 2"
    cells = {"ACCOUNT NAME": spec.supplier.name, "BANK": bank}
    _cells(pen, 713, 26, (left, middle, right), cells)
    cells = {"IBAN": iban, "BIC": "HBCKIE2D", "PAYMENT REFERENCE": spec.number}
    _cells(pen, 739, 26, (left, 210, middle, right), cells)
    small = (
        "Please contact us within 7 days should there be any discrepancies.",
        "All business is subject to the standard trading conditions of the Irish International "
        "Freight Association, which we send on request.",
        f"Registered in Ireland No. {registered}.",
    )
    _stack(pen, left, 780, small, 9, size=7)


# --- American software subscription ------------------------------------------


def _subscription(pen: Pen, spec: InvoiceSpec) -> None:
    """Hardly any lines. The amount and the day to pay it stand in a sentence above the table."""
    extra = random.Random(spec.supplier.tax_id)
    left, right, bottom = 46.0, pen.width - 46, pen.height - 34
    violet, mist = (0.36, 0.28, 0.85), (0.87, 0.87, 0.9)
    due = _day(spec, spec.due)
    amount_due = None if spec.total is None else f"{spec.money(spec.total)} {spec.currency}"
    first = (_start(spec).replace(day=1) + timedelta(days=32)).replace(day=1)
    columns = (
        ("Description", left, "left"),
        ("Qty", 360, "right"),
        ("Unit price", 432, "right"),
        ("Tax" if spec.tax else "", 480, "right"),
        ("Amount", right, "right"),
    )

    def period(description: str) -> str | None:
        """Subscriptions are paid in advance, from the first of the next month."""
        months = {"month": 1, "year": 12}.get(_article(description)[0])
        if months is None:
            return None
        years, month = divmod(first.month - 1 + months, 12)
        last = date(first.year + years, month + 1, 1) - timedelta(days=1)
        year = "" if last.year == first.year else f", {first.year}"
        return f"{first:%b} 1{year} – {last:%b} {last.day}, {last.year}"

    def heading() -> None:
        _put(pen, left, 64, "Invoice", size=21, bold=True)
        pen.canvas.setFillColorRGB(*violet)
        pen.canvas.roundRect(right - 34, pen.height - 76, 34, 34, 8, stroke=0, fill=1)
        initial = spec.supplier.name[0]
        _put(pen, right - 17, 66, initial, size=20, bold=True, align="centre", colour=WHITE)
        y = 94.0
        for label, value in (
            ("Invoice number", spec.number),
            ("Date of issue", _day(spec, spec.issued) if spec.issued else None),
            ("Date due", due),
            ("PO number", _digits(extra, 7)),
        ):
            if value:
                _put(pen, left, y, label, bold=label == "Invoice number")
                _put(pen, 136, y, value, bold=label == "Invoice number")
                y += 14
        _put(pen, left, 172, spec.supplier.name, 205, bold=True)
        lines = (*spec.supplier.address, "United States", spec.supplier.email)
        _stack(pen, left, 185, lines, 13, 205)
        if spec.customer:
            _put(pen, 262, 172, "Bill to", bold=True)
            lines = (*spec.customer.address, "United States", spec.customer.email)
            _stack(pen, 262, 185, (spec.customer.name, *lines), 13, 250)
        headline = f"{amount_due} due {due}" if amount_due else f"Payment due {due}"
        _put(pen, left, 284, headline, size=15, bold=True)
        _put(pen, left, 303, "Pay online", bold=True, colour=violet)

    def foot(page: int, pages: int) -> None:
        pen.rule(left, right, bottom - 14)
        summary = f"{amount_due} due {due}" if amount_due else f"due {due}"
        summary = f"{spec.number} · {summary}" if spec.number else summary
        _put(pen, left, bottom, summary, size=8, colour=GREY)
        _put(pen, right, bottom, f"Page {page} of {pages}", size=8, colour=GREY, align="right")

    heights = [32.0 if period(item.description) else 21.0 for item in spec.items]
    sheets = _sheets(heights, bottom - 380, bottom - 105, closing=110)
    for page, lines in enumerate(sheets, 1):
        if page > 1:
            pen.next_page()
        else:
            heading()
        pen.y = 338.0 if page == 1 else 60.0
        _row(pen, pen.y, columns, size=8, colour=GREY)
        pen.rule(left, right, pen.y + 7)
        pen.y += 23
        for index in lines:
            item = spec.items[index]
            values = (
                item.description,
                str(item.quantity),
                spec.money(item.unit_price),
                f"{spec.tax_rate}%" if spec.tax else None,
                spec.money(item.amount),
            )
            _row(pen, pen.y, columns, values)
            _put(pen, left, pen.y + 11.5, period(item.description), size=8, colour=GREY)
            pen.y += heights[index]
        pen.canvas.setStrokeColorRGB(*mist)
        foot(page, len(sheets))

    pen.y += 6
    base = "" if spec.subtotal is None else f" on {spec.money(spec.subtotal)}"
    for label, amount in (
        ("Subtotal", spec.subtotal),
        ("Total excluding tax", spec.subtotal if spec.tax else None),
        (f"Sales tax ({spec.tax_rate}%{base})", spec.tax),
        ("Total", spec.total),
        ("Amount due", spec.total),
    ):
        if amount is not None:
            last = label == "Amount due"
            pen.rule(312, right, pen.y - 13)
            _put(pen, 312, pen.y, label, bold=last)
            text = amount_due if last else spec.money(amount)
            _put(pen, right, pen.y, text, bold=last, align="right")
            pen.y += 19


# --- Electrician in New Zealand ----------------------------------------------


def _callout(pen: Pen, spec: InvoiceSpec) -> None:
    """A coloured band on top, the key facts in a panel, the balance in a coloured box."""
    extra = random.Random(spec.supplier.tax_id)
    left, right = 40.0, pen.width - 40
    green, orange, pale = (0.05, 0.31, 0.3), (0.96, 0.62, 0.2), (0.945, 0.955, 0.95)
    job, phone = _digits(extra, 4), f"0800 555 {_digits(extra, 3)}"
    account = f"12-{_digits(extra, 4)}-0{_digits(extra, 6)}-00"
    done = _start(spec) - timedelta(days=extra.randint(1, 9))
    columns = (
        ("Description", left + 8, "left"),
        ("Price", 376, "right"),
        ("Qty", 430, "right"),
        (f"Amount ({spec.currency})", right - 8, "right"),
    )

    def band(page: int, pages: int) -> None:
        height = 88.0 if page == 1 else 40.0
        _area(pen, 0, 0, pen.width, height, green)
        _area(pen, 0, height, pen.width, height + 4, orange)
        if page == 1:
            trade = "Registered electricians. Installation, repairs, testing."
            contact = (spec.supplier.email, ", ".join(spec.supplier.address))
            _put(pen, left, 45, spec.supplier.name, 310, size=20, bold=True, colour=WHITE)
            _put(pen, left, 63, trade, colour=WHITE)
            _put(pen, right, 36, phone, size=13, bold=True, align="right", colour=WHITE)
            _stack(pen, right, 51, contact, 12, 190, size=8.5, align="right", colour=WHITE)
        else:
            title = f"Tax invoice {spec.number}" if spec.number else "Tax invoice"
            _put(pen, left, 25, spec.supplier.name, 300, bold=True, colour=WHITE)
            _put(pen, right, 25, f"{title}, page {page} of {pages}", align="right", colour=WHITE)

    def heading() -> None:
        digits = spec.supplier.tax_id[2:]
        _put(pen, left, 128, "Tax invoice", size=20, bold=True, colour=green)
        _put(pen, left, 143, f"GST number {digits[:3]}-{digits[3:6]}-{digits[6:]}", size=8.5)
        if spec.customer:
            _put(pen, left, 172, "Customer", size=8, colour=GREY)
            _put(pen, left, 186, spec.customer.name, 172, size=10, bold=True)
            _stack(pen, left, 199, spec.customer.address, 13, 172)
            _put(pen, 226, 172, "Site", size=8, colour=GREY)
            _stack(pen, 226, 186, spec.customer.address, 13, 172)
        _area(pen, 412, 108, right, 262, pale)
        y = 124.0
        for label, value in (
            ("Invoice #", spec.number),
            ("Date", _day(spec, spec.issued) if spec.issued else None),
            ("Due", _day(spec, spec.due)),
            ("Job", job),
        ):
            if value:
                _put(pen, 424, y, label, size=8, colour=GREY)
                _put(pen, 424, y + 14, value, size=11, bold=True)
                y += 36
        report = (
            f"Attended {_day(spec, done)}. Parts and labour as listed below.",
            "Work tested. Certificate of compliance to follow by email.",
        )
        _stack(pen, left, 284, report, 13)

    sheets = _sheets([19.0] * len(spec.items), 445, 690, closing=130)
    for page, lines in enumerate(sheets, 1):
        if page > 1:
            pen.next_page()
        else:
            heading()
        band(page, len(sheets))
        pen.y = 326.0 if page == 1 else 74.0
        _area(pen, left, pen.y - 13, right, pen.y + 6, green)
        _row(pen, pen.y, columns, bold=True, colour=WHITE)
        pen.y += 19
        for index in lines:
            item = spec.items[index]
            if index % 2:
                _area(pen, left, pen.y - 13, right, pen.y + 6, pale)
            price, amount = spec.money(item.unit_price), spec.money(item.amount)
            _row(pen, pen.y, columns, (item.description, price, str(item.quantity), amount))
            pen.y += 19

    pen.canvas.setStrokeColorRGB(*green)
    pen.rule(left, right, pen.y - 13)
    pen.y += 7
    _put(pen, left, pen.y, "How to pay", bold=True, colour=green)
    ways = ["Internet banking", f"Account name: {spec.supplier.name}", f"Account number: {account}"]
    if spec.number:
        ways.append(f"Reference: {spec.number}")
    _stack(pen, left, pen.y + 14, ways, 13, 280)
    for label, amount in (
        ("Subtotal", spec.subtotal),
        (f"GST {spec.tax_rate}%", spec.tax),
        ("Total including GST", spec.total),
        ("Paid", None if spec.total is None else Decimal(0)),
    ):
        if amount is not None:
            _put(pen, 340, pen.y, label)
            _put(pen, right - 8, pen.y, spec.money(amount), align="right")
            pen.y += 16
    if spec.total is not None:
        _area(pen, 332, pen.y - 9, right, pen.y + 17, orange)
        _put(pen, 340, pen.y + 8, "Balance due", size=11, bold=True)
        balance = spec.money(spec.total)
        _put(pen, right - 8, pen.y + 8, balance, size=13, bold=True, align="right")
    small = (
        "This is a payment claim under the Construction Contracts Act 2002.",
        "Goods remain our property until they are paid for in full. Collection costs and interest "
        "of 2% per month may be added to overdue accounts.",
    )
    _stack(pen, left, pen.height - 36, small, 10, size=7.5, colour=GREY)


# --- Indian dealer with the usual accounting program -------------------------

STATES = (  # with their codes for the tax on goods and services
    ("Gujarat", "24"),
    ("Haryana", "06"),
    ("Karnataka", "29"),
    ("Maharashtra", "27"),
    ("Tamil Nadu", "33"),
    ("Telangana", "36"),
    ("Uttar Pradesh", "09"),
)
ONES = (
    "Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen "
    "Fifteen Sixteen Seventeen Eighteen Nineteen"
)
TENS = "Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety"


def _words(number: int) -> str:
    """A whole number in words, counted in crores and lakhs."""
    for size, name in ((10**7, "Crore"), (10**5, "Lakh"), (1000, "Thousand"), (100, "Hundred")):
        if number >= size:
            rest = f" {_words(number % size)}" if number % size else ""
            return f"{_words(number // size)} {name}{rest}"
    if number < 20:
        return ONES.split()[number]
    ten = TENS.split()[number // 10 - 2]
    return f"{ten} {ONES.split()[number % 10]}" if number % 10 else ten


def _in_words(value: Decimal | None) -> str | None:
    """A small invoice with a wrong total can come to less than nothing."""
    if value is None:
        return None
    rupees, paise = divmod(int(abs(value) * 100), 100)
    parts = [_words(rupees)] if rupees or not paise else []
    if paise:
        parts.append(f"{_words(paise)} paise")
    return f"INR {'Minus ' if value < 0 else ''}{' and '.join(parts)} Only"


def _rupees(value: Decimal | None) -> str | None:
    """Digits in the Indian groups: 12,34,567.00."""
    if value is None:
        return None
    return re.sub(r"(?<=\d)(?=(\d\d)*\d{3}\.)", ",", f"{value:.2f}")


def _voucher(pen: Pen, spec: InvoiceSpec) -> None:
    """Ruled from top to bottom, with the tax below the goods in the same columns."""
    extra = random.Random(spec.supplier.tax_id)
    left, middle, right = 36.0, 296.0, pen.width - 36
    top, table, foot = 122.0, 332.0, 612.0  # of the ruled part, the goods and the totals
    states = extra.sample(STATES, 2)
    tax_numbers = [
        f"{code}{''.join(extra.choices(ascii_uppercase, k=5))}{_digits(extra, 4)}"
        f"{extra.choice(ascii_uppercase)}1Z{extra.randrange(10)}"
        for _, code in states
    ]
    order, note, carrier = _digits(extra, 5), _digits(extra, 4), _digits(extra, 6)
    ordered = _start(spec) - timedelta(days=extra.randint(6, 25))
    sent = _start(spec) - timedelta(days=extra.randint(1, 4))
    reference, acknowledged = f"{extra.getrandbits(256):064x}", f"1126{_digits(extra, 11)}"
    account, branch = _digits(extra, 14), _digits(extra, 4)
    edges = (left, 60, 256, 302, 360, 416, 452, right)
    columns = (
        ("Sl No.", 56, "right"),
        ("Description of Goods", 64, "left"),
        ("HSN/SAC", 298, "right"),
        ("Quantity", 356, "right"),
        ("Rate", 412, "right"),
        ("per", 420, "left"),
        ("Amount (Rs.)", right - 4, "right"),
    )

    def party(y: float, who: Party | None, index: int) -> None:
        if who:
            street, _, town = ", ".join(who.address).rpartition(", ")
            state = f"State Name : {states[index][0]}, Code : {states[index][1]}"
            lines = (street, town, f"GSTIN/UIN : {tax_numbers[index]}", state)
            _put(pen, left + 4, y, who.name, middle - left - 8, size=9, bold=True)
            _stack(pen, left + 4, y + 10.5, lines, 10.5, middle - left - 8)

    def form(page: int, end: float) -> None:
        """What every page has: the parties, the details of the sale and the empty table."""
        title = "Tax Invoice" + (f" (Page {page})" if page > 1 else "")
        _put(pen, pen.width / 2, 42, title, size=12, bold=True, align="centre")
        _put(pen, 470, 42, "(ORIGINAL FOR RECIPIENT)", size=7, align="right")
        issued = _day(spec, spec.issued) if spec.issued else None
        facts = {"IRN": reference, "Ack No.": acknowledged, "Ack Date": issued}
        for row, (label, value) in enumerate(facts.items()):
            if value:
                _put(pen, left, 66 + row * 12, label)
                _put(pen, 80, 66 + row * 12, f": {value}", 390)
        _put(pen, right - 33, 42, "e-Invoice", size=8, bold=True, align="centre")
        picture = Drawing(66, 66)
        picture.add(QrCodeWidget(reference, barWidth=66, barHeight=66, barBorder=0))
        renderPDF.draw(picture, pen.canvas, right - 66, pen.height - 114)

        _frame(pen, left, top, right, end)
        _uprights(pen, (middle,), top, table)
        party(top + 11, spec.supplier, 0)
        _put(pen, left + 4, top + 63.5, f"E-Mail : {spec.supplier.email}", middle - left - 8)
        for y, title in ((top + 70, "Consignee (Ship to)"), (top + 140, "Buyer (Bill to)")):
            pen.rule(left, middle, y)
            _put(pen, left + 4, y + 10, title, size=7.5)
            party(y + 20.5, spec.customer, 1)
        town = ", ".join(spec.customer.address).split(", ")[-1] if spec.customer else ""
        details: Sequence[Mapping[str, str | None]] = (
            {"Invoice No.": spec.number, "Dated": issued},
            {"Delivery Note": f"DN/{note}", "Mode/Terms of Payment": "30 Days"},
            {"Reference No. & Date.": None, "Other References": f"Due on {_day(spec, spec.due)}"},
            {"Buyer's Order No.": f"PO/{order}", "Dated": _day(spec, ordered)},
            {"Dispatch Doc No.": f"LR {carrier}", "Delivery Note Date": _day(spec, sent)},
            {"Dispatched through": "Road", "Destination": re.sub(r"[ -]\d{6}$", "", town)},
        )
        for row, cells in enumerate(details):
            places = (middle, 428, right)
            _cells(pen, top + 30 * row, 30, places, cells, size=7.5, colour=BLACK, bold=True)
        _put(pen, middle + 4, top + 190, "Terms of Delivery", size=7.5)

        pen.rule(left, right, table)
        pen.rule(left, right, table + 16)
        _uprights(pen, edges[1:-1], table, end)
        for (x0, x1), (title, _, _) in zip(pairwise(edges), columns, strict=True):
            _put(pen, (x0 + x1) / 2, table + 11, title, x1 - x0 - 4, size=8, align="centre")

    sheets = _sheets([13.0] * len(spec.items), 435, 435, closing=435 - 17 * 13)
    for page, lines in enumerate(sheets, 1):
        if page > 1:
            pen.next_page()
        last = page == len(sheets)
        form(page, foot if last else 796.0)
        pen.y = table + 29
        for index in lines:
            item = spec.items[index]
            unit, tariff = _article(item.description)
            unit = {"each": "Nos", "hour": "Hrs"}.get(unit, unit.title())
            quantity = f"{item.quantity} {unit}"
            light = (str(index + 1), None, tariff, None, _rupees(item.unit_price), unit, None)
            heavy = (None, item.description, None, quantity, None, None, _rupees(item.amount))
            _row(pen, pen.y, columns, light)
            _row(pen, pen.y, columns, heavy, bold=True)
            pen.y += 13
        if not last:
            _put(pen, right, 808, f"continued to page number {page + 1}", align="right")

    # The sum of the goods has no name in this program.
    subtotal, tax, total = _rupees(spec.subtotal), _rupees(spec.tax), _rupees(spec.total)
    if subtotal:
        pen.rule(452, right, pen.y - 9)
        _put(pen, right - 4, pen.y + 2, subtotal, align="right")
    if tax:
        _put(pen, 252, pen.y + 18, "Output IGST", bold=True, align="right")
        _put(pen, 412, pen.y + 18, str(spec.tax_rate), align="right")
        _put(pen, 420, pen.y + 18, "%")
        _put(pen, right - 4, pen.y + 18, tax, bold=True, align="right")

    _frame(pen, left, foot, right, foot + 16)
    _uprights(pen, edges[1:-1], foot, foot + 16)
    _put(pen, 252, foot + 11, "Total", align="right")
    _put(pen, right - 4, foot + 11, total and f"Rs. {total}", size=9, bold=True, align="right")
    _frame(pen, left, foot + 16, right, foot + 44)
    _put(pen, left + 4, foot + 26, "Amount Chargeable (in words)", size=7.5)
    _put(pen, right - 4, foot + 26, "E. & O.E", size=7.5, align="right")
    _put(pen, left + 4, foot + 39, _in_words(spec.total), 515, size=9, bold=True)
    _frame(pen, left, foot + 44, right, foot + 72)
    pen.rule(left, right, foot + 58)
    _uprights(pen, (230, 330, 440), foot + 44, foot + 72)
    for x, title, value in (
        (230, "Taxable Value", subtotal),
        (330, "IGST Rate", tax and f"{spec.tax_rate}%"),
        (440, "IGST Amount", tax),
        (right, "Total Tax Amount", tax),
    ):
        _put(pen, x - 6, foot + 54, title, size=8, align="right")
        _put(pen, x - 6, foot + 68, value, align="right")

    _frame(pen, left, foot + 72, right, foot + 188)
    if tax:
        _put(pen, left + 4, foot + 83, "Tax Amount (in words) :", size=7.5)
        _put(pen, 128, foot + 83, _in_words(spec.tax), 425, bold=True)
    _put(pen, left + 4, foot + 97, f"Company's PAN : {tax_numbers[0][2:12]}")
    declaration = (
        "Declaration",
        "We declare that this invoice shows the actual price of",
        "the goods described and that all particulars are true",
        "and correct.",
    )
    _stack(pen, left + 4, foot + 111, declaration, 9.5, size=7.5)
    bank = (
        "Company's Bank Details",
        "Bank Name : Peoples Commercial Bank",
        f"A/c No. : {account}",
        f"Branch & IFS Code : {states[0][0]} & PCBK000{branch}",
    )
    _stack(pen, middle + 4, foot + 97, bank, 10.5, 255)
    pen.rule(left, right, foot + 146)
    _uprights(pen, (middle,), foot + 146, foot + 188)
    _put(pen, left + 4, foot + 156, "Customer's Seal and Signature", size=7.5)
    _put(pen, right - 4, foot + 157, f"for {spec.supplier.name}", 250, bold=True, align="right")
    _put(pen, right - 4, foot + 183, "Authorised Signatory", size=7.5, align="right")
    end = "This is a Computer Generated Invoice"
    _put(pen, pen.width / 2, foot + 199, end, size=8, align="centre")


# --- South African wholesaler with printed forms -----------------------------

ENGLISH = {  # the addresses are in isiZulu
    "Umgwaqo": "Road",
    "Indlela": "Avenue",
    "Isitaladi": "Street",
    "Ithafa": "Park",
    "Indawo": "Place",
    "eGoli": "Johannesburg",
    "eThekwini": "Durban",
    "iBhayi": "Gqeberha",
    "iKapa": "Cape Town",
    "uMgungundlovu": "Pietermaritzburg",
}


def _wholesale(pen: Pen, spec: InvoiceSpec) -> None:
    """A printed form in blue, filled in by a printer with fixed columns."""
    extra = random.Random(spec.supplier.tax_id)
    left, right = 34.0, pen.width - 34
    blue, mist = (0.13, 0.27, 0.53), (0.87, 0.9, 0.96)
    form = Pen(pen.canvas, (pen.width, pen.height), "Helvetica", 8)
    order, note, rep = _digits(extra, 5), _digits(extra, 6), f"{extra.randrange(1, 30):02}"
    registered = f"20{extra.randrange(10, 24)}/{_digits(extra, 6)}/07"
    phone = f"(0{extra.choice((11, 12, 21, 31, 41))}) 555 0{_digits(extra, 3)}"
    account, *tax_numbers = (f"4{_digits(extra, 9)}" for _ in range(3))
    rate = f"{spec.tax_rate:.2f}".replace(".", ",")
    edges = (left, 92, 264, 314, 350, 412, 448, 486, right)
    columns = (
        ("Code", 38, "left"),
        ("Description", 96, "left"),
        ("Quantity", 310, "right"),
        ("Unit", 318, "left"),
        ("Unit Price", 408, "right"),
        ("Disc %", 444, "right"),
        ("VAT %", 482, "right"),
        ("Nett Price", right - 4, "right"),
    )
    totals = {
        "Sub Total": spec.subtotal,
        "Discount": spec.discount,
        "Amount Excl VAT": None if spec.subtotal is None else spec.subtotal - spec.discount,
        f"VAT @ {rate}%": spec.tax,
        "Delivery": spec.shipping,
    }

    def rand(value: Decimal) -> str:
        """Thousands stand apart, and cents behind a comma: 1 234,56."""
        return spec.money(value, symbol=False).replace(".", "\u00a0")

    def address(party: Party) -> list[str]:
        words = re.sub(r"[A-Za-z]+", lambda word: ENGLISH.get(word[0], word[0]), party.address[0])
        return words.split(", ")

    def printed(x: float, y: float, text: str, width: float = 0, **style) -> None:
        _put(form, x, y, text, width, colour=blue, **style)

    def letterhead(page: int, pages: int) -> None:
        printed(left, 52, spec.supplier.name, 320, size=16, bold=True)
        lines = [
            ", ".join(address(spec.supplier)),
            f"Tel {phone}    {spec.supplier.email}",
            f"Reg No {registered}    VAT Reg No {tax_numbers[0]}",
        ]
        _stack(form, left, 66, lines, 10.5, colour=blue)
        printed(right, 52, "TAX INVOICE", size=16, bold=True, align="right")
        _frame(pen, 372, 62, right, 128, 5)
        for y, label, value in (
            (74, "Document No", spec.number),
            (90, "Date", spec.day(spec.issued) if spec.issued else None),
            (106, "Due Date", spec.day(spec.due)),
            (122, "Page", f"{page} of {pages}"),
        ):
            printed(380, y, label)
            _put(pen, 452, y, value, bold=label == "Document No")
        code = tax_number = None
        lines = []
        if spec.customer:
            code, tax_number = f"{spec.customer.name[:3].upper()}{rep}1", tax_numbers[1]
            lines = [spec.customer.name, *address(spec.customer)]
        for x0, x1, label in ((left, 292, "INVOICE TO"), (303, right, "DELIVER TO")):
            _frame(pen, x0, 138, x1, 206, 5)
            printed(x0 + 7, 149, label, size=6.5, bold=True)
            _stack(pen, x0 + 7, 162, lines, 12, x1 - x0 - 14)
        details = {
            "ACCOUNT": code,
            "YOUR ORDER NO": f"PO{order}",
            "REP": rep,
            "CUSTOMER VAT NO": tax_number,
            "DELIVERY NOTE": f"DN{note}",
            "TERMS": "30 DAYS NETT",
        }
        places = (left, 110, 200, 240, 336, 430, right)
        _cells(pen, 214, 26, places, details, form=form, colour=blue)

    def boxes() -> None:
        """The table and what is below it are there on every page, filled in or not."""
        _area(pen, left, 249, right, 264, mist)
        _frame(pen, left, 249, right, 640)
        pen.rule(left, right, 264)
        _uprights(pen, edges[1:-1], 249, 640)
        for (x0, x1), (title, _, _) in zip(pairwise(edges), columns, strict=True):
            printed((x0 + x1) / 2, 259.5, title, size=7.5, bold=True, align="centre")
        for x0, x1 in ((left, 198), (204, 368), (374, right)):
            _frame(pen, x0, 650, x1, 758, 5)
        printed(left + 7, 661, "RECEIVED IN GOOD ORDER", size=6.5, bold=True)
        for y, label in ((688, "Name"), (712, "Signature"), (736, "Date")):
            printed(left + 7, y, label)
            pen.rule(82, 190, y + 2)
        printed(211, 661, "BANKING DETAILS", size=6.5, bold=True)
        bank = ("Peoples Merchant Bank", "Branch code 250 117", f"Account no {account}")
        lines = (*bank, "Use your account code as reference")
        _stack(form, 211, 678, lines, 13, colour=blue)
        for row, label in enumerate(totals):
            printed(381, 662 + row * 16, label)
            pen.rule(374, right, 666.5 + row * 16)
        printed(381, 750, "TOTAL DUE", size=9, bold=True)
        small = (
            "Goods remain the property of the seller until paid for in full. Claims must be "
            "reported within 7 days of delivery. Interest is charged on overdue accounts. E & O E."
        )
        printed(left, 772, small, size=6.5)

    sheets = _sheets([14.5] * len(spec.items), 366, 366, closing=0)
    for page, lines in enumerate(sheets, 1):
        if page > 1:
            pen.next_page()
        pen.canvas.setStrokeColorRGB(*blue)
        letterhead(page, len(sheets))
        boxes()
        pen.y = 278.0
        for item in (spec.items[index] for index in lines):
            unit, tariff = _article(item.description)
            values = (
                f"{item.description[:3].upper()}{tariff[-3:]}",
                item.description,
                f"{item.quantity:.2f}".replace(".", ","),
                unit.title(),
                rand(item.unit_price),
                "0,00",
                rate if spec.tax else None,
                rand(item.amount),
            )
            _row(pen, pen.y, columns, values)
            pen.y += 14.5
        if page < len(sheets):
            _put(pen, right - 7, 750, "CONTINUED", align="right")

    for row, amount in enumerate(totals.values()):
        if amount is not None:
            _put(pen, right - 7, 662 + row * 16, f"R {rand(amount)}", align="right")
    if spec.total is not None:
        _put(pen, right - 7, 750, f"R {rand(spec.total)}", size=10, bold=True, align="right")


# --- Canadian engineering office ---------------------------------------------

PROJECTS = (
    "Condition assessment of the pump house",
    "Retaining wall and drainage, north yard",
    "Warehouse extension, phase 2",
)


def _timesheet(pen: Pen, spec: InvoiceSpec) -> None:
    """Each line with its day and who did it. The office has its address at the foot."""
    extra = random.Random(spec.supplier.tax_id)
    left, right = 54.0, pen.width - 54
    red = (0.5, 0.11, 0.13)
    until = _start(spec).replace(day=1) - timedelta(days=1)
    month = [until.replace(day=1) + timedelta(days=count) for count in range(until.day)]
    project, title = f"{extra.randrange(24, 27)}-{_digits(extra, 3)}", extra.choice(PROJECTS)
    reference, phone = _digits(extra, 5), f"(204) 555-0{extra.randrange(100, 200)}"
    staff = ["".join(extra.choices("ABCDEHJKLMNPRST", k=3)) for _ in range(3)]
    workdays = [day for day in month if day.weekday() < 5]
    worked = sorted(extra.choices(workdays, k=len(spec.items)))
    columns = (
        ("Date", left, "left"),
        ("By", 145, "left"),
        ("Services and expenses", 178, "left"),
        ("Hours / Qty", 402, "right"),
        ("Rate", 466, "right"),
        (f"Amount ({spec.currency})", right, "right"),
    )

    def address(party: Party) -> list[str]:
        """Both taxes are those of Manitoba, so everybody is at home there."""
        code = r", [A-Z]{2} [A-Z](\d[A-Z]) ?(\d[A-Z]\d)$"
        return [re.sub(code, r", MB  R\1 \2", line) for line in party.address]

    def heavy_rule(y: float) -> None:
        pen.canvas.setLineWidth(1.2)
        pen.canvas.line(left, pen.height - y, right, pen.height - y)

    def heading() -> None:
        _put(pen, left, 64, spec.supplier.name, 360, size=19, bold=True, colour=red)
        _put(pen, left, 79, "Consulting Engineers", size=11)
        _put(pen, right, 64, "Invoice", size=19, align="right")
        y = 116.0
        for label, value in (
            ("Invoice No.", spec.number),
            ("Invoice date", _day(spec, spec.issued) if spec.issued else None),
            ("Payment due", _day(spec, spec.due)),
            ("Project No.", project),
            ("Your reference", f"WO {reference}"),
        ):
            if value:
                _put(pen, left, y, label, colour=GREY)
                _put(pen, 136, y, value)
                y += 14
        if spec.customer:
            _put(pen, 322, 116, "Client", colour=GREY)
            _put(pen, 322, 130, spec.customer.name, right - 322, size=11, bold=True)
            lines = (*address(spec.customer), "Attention: Accounts Payable")
            _stack(pen, 322, 143, lines, 13, right - 322)
        span = f"{_day(spec, month[0])} to {_day(spec, until)}"
        _put(pen, left, 212, f"Project {project}: {title}", size=11, bold=True)
        _put(pen, left, 226, f"Professional services from {span}")

    def foot(page: int, pages: int) -> None:
        digits = spec.supplier.tax_id[2:]
        lines = (
            " · ".join((spec.supplier.name, *address(spec.supplier))),
            f"Tel. {phone} · {spec.supplier.email} · GST {digits} RT0001 · PST {digits[3:]}-2",
        )
        pen.rule(left, right, pen.height - 52)
        _stack(pen, pen.width / 2, pen.height - 40, lines, 11, size=8.5, align="centre")
        if pages > 1:
            _put(pen, right, 40, f"Page {page} of {pages}", size=9, align="right")
        if page > 1 and spec.number:
            _put(pen, left, 40, f"Invoice No. {spec.number}", size=9)

    sheets = _sheets([16.0] * len(spec.items), 450, 640, closing=170)
    for page, lines in enumerate(sheets, 1):
        if page > 1:
            pen.next_page()
        else:
            heading()
        pen.canvas.setStrokeColorRGB(*red)
        foot(page, len(sheets))
        pen.y = 258.0 if page == 1 else 74.0
        heavy_rule(pen.y - 14)
        _row(pen, pen.y, columns, bold=True)
        pen.rule(left, right, pen.y + 6)
        pen.y += 21
        for index in lines:
            item = spec.items[index]
            by_hand = _article(item.description)[0] in ("hour", "visit", "page")
            values = (
                _day(spec, worked[index]),
                staff[index % 3] if by_hand else None,
                item.description,
                f"{item.quantity:.2f}",
                _plain(spec, item.unit_price),
                _plain(spec, item.amount),
            )
            _row(pen, pen.y, columns, values)
            pen.y += 16

    # The federal tax is 5 of the 12 percent. The rest is the tax of the province.
    federal = provincial = None
    if spec.tax is not None:
        federal = (spec.tax * 5 / spec.tax_rate).quantize(CENT, ROUND_HALF_UP)
        provincial = spec.tax - federal
    heavy_rule(pen.y - 9)
    pen.y += 7
    for label, amount in (
        ("Total services and expenses", _plain(spec, spec.subtotal)),
        ("Less courtesy discount", f"({_plain(spec, spec.discount)})" if spec.discount else None),
        ("GST 5%", _plain(spec, federal)),
        ("PST 7%", _plain(spec, provincial)),
        ("Courier, at cost", _plain(spec, spec.shipping or None)),
    ):
        if amount:
            _put(pen, 178, pen.y, label)
            _put(pen, right, pen.y, amount, align="right")
            pen.y += 16
    if spec.total is not None:
        pen.rule(178, right, pen.y - 10)
        pen.y += 5
        _put(pen, 178, pen.y, "Total this invoice", size=12, bold=True)
        _put(pen, right, pen.y, spec.money(spec.total), size=12, bold=True, align="right")
        pen.y += 16
    closing = (
        "Previous invoices outstanding: none. Thank you.",
        "Payment by cheque or direct deposit. Interest of 1.5% per month (18% per year) is "
        "charged on overdue accounts.",
    )
    _stack(pen, left, pen.y + 18, closing, 13, size=9.5)


OTHERS_2: dict[str, Layout] = {
    "freight": Layout(
        title="Irish, with a grid of shipment details",
        draw=_freight,
        size=A4,
        font="Helvetica",
        body=8.5,
        locale=Locale("en_IE", "EUR", "€", False, ("%d-%b-%Y", "%d/%m/%Y"), ("23",)),
    ),
    "subscription": Layout(
        title="American, for a software subscription",
        draw=_subscription,
        size=LETTER,
        font="Helvetica",
        body=9,
        locale=Locale(
            "en_US", "USD", "$", False, ("%B %d, %Y", "%b %d, %Y"), ("0", "6.25", "8.875")
        ),
    ),
    "callout": Layout(
        title="New Zealand, from an electrician, with a coloured band",
        draw=_callout,
        size=A4,
        font="Helvetica",
        body=9.5,
        locale=Locale("en_NZ", "NZD", "$", False, ("%d %B %Y", "%d/%m/%Y"), ("15",)),
    ),
    "voucher": Layout(
        title="Indian, ruled all over, with the total in words",
        draw=_voucher,
        size=A4,
        font="Helvetica",
        body=8.5,
        locale=Locale("en_IN", "INR", "₹", False, ("%d-%b-%y",), ("18", "12")),
    ),
    "wholesale": Layout(
        title="South African, typed on a printed form",
        draw=_wholesale,
        size=A4,
        font="Courier",
        body=9,
        locale=Locale("zu_ZA", "ZAR", "R", True, ("%Y/%m/%d", "%d/%m/%Y"), ("15",)),
        adjustable=True,
    ),
    "timesheet": Layout(
        title="Canadian, billing hours, with two taxes",
        draw=_timesheet,
        size=LETTER,
        font="Times-Roman",
        body=10,
        locale=Locale("en_CA", "CAD", "$", False, ("%B %d, %Y", "%Y-%m-%d"), ("12",)),
        adjustable=True,
        two_taxes=True,
    ),
}
