"""Seven simple invoice layouts and a till receipt, which most tests use."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from reportlab.lib.pagesizes import A4, LETTER

from evaluation.drawing import Layout, Locale, Pen, printable
from evaluation.invoices import CENT, InvoiceSpec


def _items(
    pen: Pen,
    spec: InvoiceSpec,
    columns: dict[str, float],
    heads: dict[str, str],
    leading: float = 16,
) -> None:
    """Draw the line-item table, continuing on new pages when needed."""

    def header() -> None:
        for name, x in columns.items():
            pen.text(x, heads[name], bold=True, right=name not in ("no", "description"))
        pen.y += 6
        pen.rule(40, pen.width - 40)
        pen.y += leading - 2

    header()
    for index, item in enumerate(spec.items, 1):
        if pen.y > pen.height - 170:
            pen.text(pen.width - 40, "Continued on next page", right=True)
            pen.next_page()
            header()
        values = {
            "no": str(index),
            "description": item.description,
            "quantity": str(item.quantity),
            "unit_price": spec.money(item.unit_price, symbol=False),
            "tax_rate": f"{spec.tax_rate}%",
            "amount": spec.money(item.amount, symbol=False),
        }
        for name, x in columns.items():
            pen.text(x, values[name], right=name not in ("no", "description"))
        pen.y += leading
    pen.y += 4


def _totals(
    pen: Pen,
    rows: Sequence[tuple[str, str | None, bool]],
    label_x: float,
    value_x: float,
    leading: float = 16,
) -> None:
    for label, value, bold in rows:
        if value is not None:
            pen.text(label_x, label, bold=bold)
            pen.text(value_x, value, bold=bold, right=True)
            pen.y += leading


def _amount(spec: InvoiceSpec, value: Decimal | None) -> str | None:
    return None if value is None else spec.money(value)


def _optional(spec: InvoiceSpec, value: Decimal, negative: bool = False) -> str | None:
    return None if not value else ("-" if negative else "") + spec.money(value)


def _classic(pen: Pen, spec: InvoiceSpec) -> None:
    pen.text(40, spec.supplier.name, size=16, bold=True)
    pen.text(pen.width - 40, "INVOICE", size=20, bold=True, right=True)
    for line in (*spec.supplier.address, spec.supplier.phone, spec.supplier.email):
        pen.y += 13
        pen.text(40, line)
    pen.y += 32
    top = pen.y
    if spec.customer:
        pen.text(40, "Bill to:", bold=True)
        for line in (spec.customer.name, *spec.customer.address):
            pen.y += 13
            pen.text(40, line)
    y = top
    for label, value in (
        ("Invoice number:", spec.number),
        ("Invoice date:", spec.issued and spec.day(spec.issued)),
        ("Due date:", spec.day(spec.due)),
    ):
        if value:
            pen.text(350, label, y=y, bold=True)
            pen.text(450, value, y=y)
            y += 14
    pen.y = max(pen.y, y) + 34
    _items(
        pen,
        spec,
        {"description": 40, "quantity": 350, "unit_price": 440, "amount": 555},
        {
            "description": "Description",
            "quantity": "Qty",
            "unit_price": "Unit price",
            "amount": "Amount",
        },
    )
    _totals(
        pen,
        [
            ("Subtotal", _amount(spec, spec.subtotal), False),
            ("Discount", _optional(spec, spec.discount, negative=True), False),
            ("Shipping", _optional(spec, spec.shipping), False),
            (f"VAT ({spec.tax_rate}%)", _amount(spec, spec.tax), False),
            ("Total due", _amount(spec, spec.total), True),
        ],
        400,
        555,
    )
    pen.text(
        40,
        f"VAT registration number {spec.supplier.tax_id}. Payment within 30 days.",
        y=pen.height - 50,
    )


def _strip(pen: Pen, spec: InvoiceSpec) -> None:
    pen.text(40, "Invoice", size=26)
    pen.text(pen.width - 40, spec.supplier.name, size=13, bold=True, right=True)
    for line in spec.supplier.address:
        pen.y += 13
        pen.text(pen.width - 40, line, right=True)
    pen.y += 44
    for x, label, value in (
        (40, "INVOICE NO.", spec.number),
        (180, "ISSUED", spec.issued and spec.day(spec.issued)),
        (320, "DUE", spec.day(spec.due)),
        (450, "AMOUNT DUE", _amount(spec, spec.total)),
    ):
        if value:
            pen.text(x, label, size=7.5)
            pen.text(x, value, y=pen.y + 14, bold=True, size=11)
    pen.y += 46
    if spec.customer:
        pen.text(40, "BILLED TO", size=7.5)
        for line in (spec.customer.name, *spec.customer.address):
            pen.y += 14
            pen.text(40, line)
    pen.y += 38
    _items(
        pen,
        spec,
        {"description": 40, "quantity": 340, "unit_price": 450, "amount": pen.width - 40},
        {
            "description": "Item",
            "quantity": "Quantity",
            "unit_price": "Rate",
            "amount": "Line total",
        },
        19,
    )
    _totals(
        pen,
        [
            ("Subtotal", _amount(spec, spec.subtotal), False),
            ("Discount (5%)", _optional(spec, spec.discount, negative=True), False),
            (f"Sales tax ({spec.tax_rate}%)", _amount(spec, spec.tax), False),
            ("Shipping & handling", _optional(spec, spec.shipping), False),
            ("Total", _amount(spec, spec.total), True),
        ],
        380,
        pen.width - 40,
    )
    pen.text(40, f"Questions? {spec.supplier.email}", y=pen.height - 45)


def _boxed(pen: Pen, spec: InvoiceSpec) -> None:
    pen.text(pen.width / 2 - 40, "INVOICE", size=18, bold=True)
    pen.y += 34
    pen.text(40, spec.supplier.name, bold=True, size=12)
    right = pen.width - 40
    box_top = pen.y - 12
    for index, (label, value) in enumerate(
        (("DATE", spec.issued and spec.day(spec.issued)), ("INVOICE #", spec.number))
    ):
        x0 = right - 200 + index * 100
        pen.canvas.rect(x0, pen.height - box_top - 34, 100, 34)
        pen.text(x0 + 8, label, y=box_top + 12, size=8, bold=True)
        if value:
            pen.text(x0 + 8, value, y=box_top + 27)
    for line in (*spec.supplier.address, f"Phone {spec.supplier.phone}"):
        pen.y += 13
        pen.text(40, line)
    pen.y += 30
    if spec.customer:
        pen.text(40, "BILL TO", bold=True)
        pen.text(330, "SHIP TO", bold=True)
        for line in (spec.customer.name, *spec.customer.address):
            pen.y += 13
            pen.text(40, line)
            pen.text(330, line)
    pen.y += 34
    _items(
        pen,
        spec,
        {"quantity": 75, "description": 100, "unit_price": 440, "amount": right},
        {
            "quantity": "QTY",
            "description": "DESCRIPTION",
            "unit_price": "UNIT PRICE",
            "amount": "AMOUNT",
        },
    )
    _totals(
        pen,
        [
            ("SUBTOTAL", _amount(spec, spec.subtotal), False),
            ("TAX RATE", f"{spec.tax_rate}%", False),
            ("SALES TAX", _amount(spec, spec.tax), False),
            ("TOTAL", _amount(spec, spec.total), True),
        ],
        400,
        right,
    )
    pen.y += 20
    pen.text(40, f"Make all checks payable to {spec.supplier.name}. Thank you for your business!")


def _german(pen: Pen, spec: InvoiceSpec) -> None:
    pen.text(40, spec.supplier.name, size=14, bold=True)
    pen.y += 14
    pen.text(40, " · ".join(spec.supplier.address), size=8)
    pen.y += 46
    if spec.customer:
        for line in ("Rechnung an:", spec.customer.name, *spec.customer.address):
            pen.text(40, line)
            pen.y += 13
    y = 150.0
    for label, value in (
        ("Rechnungsnummer", spec.number),
        ("Rechnungsdatum", spec.issued and spec.day(spec.issued)),
        ("Fällig am", spec.day(spec.due)),
    ):
        if value:
            pen.text(360, label, y=y)
            pen.text(pen.width - 40, value, y=y, right=True)
            y += 14
    pen.y = max(pen.y, y) + 24
    pen.text(40, "Rechnung", size=17, bold=True)
    pen.y += 30
    _items(
        pen,
        spec,
        {"no": 40, "description": 70, "quantity": 350, "unit_price": 450, "amount": pen.width - 40},
        {
            "no": "Pos.",
            "description": "Bezeichnung",
            "quantity": "Menge",
            "unit_price": "Einzelpreis",
            "amount": "Betrag",
        },
    )
    _totals(
        pen,
        [
            ("Zwischensumme (netto)", _amount(spec, spec.subtotal), False),
            (f"MwSt. {spec.tax_rate}%", _amount(spec, spec.tax), False),
            ("Gesamtbetrag", _amount(spec, spec.total), True),
        ],
        330,
        pen.width - 40,
    )
    pen.text(
        40,
        f"USt-IdNr. {spec.supplier.tax_id} · Zahlbar innerhalb von 30 Tagen ohne Abzug.",
        y=pen.height - 48,
        size=8,
    )


def _gst(pen: Pen, spec: InvoiceSpec) -> None:
    pen.text(pen.width / 2 - 35, "TAX INVOICE", size=13, bold=True)
    pen.y += 26
    pen.text(40, spec.supplier.name, size=12, bold=True)
    for line in (*spec.supplier.address, f"GSTIN: {spec.supplier.tax_id}"):
        pen.y += 13
        pen.text(40, line)
    y = 76.0
    for label, value in (
        ("Invoice No.", spec.number),
        ("Dated", spec.issued and spec.day(spec.issued)),
    ):
        if value:
            pen.text(360, f"{label} : {value}", y=y)
            y += 15
    pen.y += 26
    if spec.customer:
        pen.text(40, f"Buyer: {spec.customer.name}")
        for line in spec.customer.address:
            pen.y += 13
            pen.text(40, line)
    pen.y += 30
    _items(
        pen,
        spec,
        {"no": 40, "description": 70, "quantity": 330, "unit_price": 420, "amount": pen.width - 40},
        {
            "no": "Sl",
            "description": "Description of goods",
            "quantity": "Qty",
            "unit_price": "Rate",
            "amount": "Amount",
        },
    )
    half = None if spec.tax is None else (spec.tax / 2).quantize(CENT, ROUND_HALF_UP)
    other = None if spec.tax is None or half is None else spec.tax - half
    _totals(
        pen,
        [
            ("Taxable value", _amount(spec, spec.subtotal), False),
            (f"CGST @ {spec.tax_rate / 2}%", _amount(spec, half), False),
            (f"SGST @ {spec.tax_rate / 2}%", _amount(spec, other), False),
            ("Grand Total", _amount(spec, spec.total), True),
        ],
        370,
        pen.width - 40,
    )
    pen.text(40, "E. & O.E.", y=pen.height - 45, size=8)


def _ledgerline(pen: Pen, spec: InvoiceSpec) -> None:
    pen.text(40, "Tax invoice", size=11)
    pen.y += 26
    pen.text(40, spec.supplier.name, size=19)
    pen.y += 15
    pen.text(40, f"ABN {spec.supplier.tax_id}   {spec.supplier.phone}", size=8)
    pen.y += 34
    left = pen.y
    pen.text(40, "To", size=8)
    if spec.customer:
        for line in (spec.customer.name, *spec.customer.address):
            pen.y += 13
            pen.text(40, line)
    for offset, (label, value) in enumerate(
        (
            ("Reference", spec.number),
            ("Issue date", spec.issued and spec.day(spec.issued)),
            ("Payment due", spec.day(spec.due)),
        )
    ):
        if value:
            pen.text(340, f"{label}  {value}", y=left + offset * 14)
    pen.y += 36
    _items(
        pen,
        spec,
        {"description": 40, "quantity": 330, "unit_price": 430, "amount": pen.width - 40},
        {
            "description": "Goods and services",
            "quantity": "Units",
            "unit_price": "Price each",
            "amount": "Total ex GST",
        },
        18,
    )
    pen.rule(330, pen.width - 40)
    pen.y += 16
    _totals(
        pen,
        [
            ("Total ex GST", _amount(spec, spec.subtotal), False),
            ("GST 10%", _amount(spec, spec.tax), False),
            ("Total inc GST", _amount(spec, spec.total), True),
        ],
        340,
        pen.width - 40,
    )


def _letter(pen: Pen, spec: InvoiceSpec) -> None:
    for line in (spec.supplier.name, *spec.supplier.address):
        pen.text(pen.width / 2 - 70, line, bold=line == spec.supplier.name, size=11)
        pen.y += 14
    pen.y += 22
    if spec.issued:
        pen.text(40, spec.day(spec.issued))
        pen.y += 24
    if spec.customer:
        pen.text(40, "Sold to")
        for line in (spec.customer.name, *spec.customer.address):
            pen.y += 13
            pen.text(40, line)
    pen.y += 26
    if spec.number:
        pen.text(40, f"Re: Invoice {spec.number}", bold=True)
    pen.y += 28
    _items(
        pen,
        spec,
        {"description": 40, "quantity": 360, "unit_price": 450, "amount": pen.width - 40},
        {
            "description": "Service",
            "quantity": "Hours / units",
            "unit_price": "Unit cost",
            "amount": "Extended",
        },
    )
    _totals(
        pen,
        [
            ("Net amount", _amount(spec, spec.subtotal), False),
            ("Less discount", _optional(spec, spec.discount, negative=True), False),
            ("Freight", _optional(spec, spec.shipping), False),
            (f"Tax at {spec.tax_rate}%", _amount(spec, spec.tax), False),
            ("Please pay", _amount(spec, spec.total), True),
        ],
        370,
        pen.width - 40,
    )


def _receipt(pen: Pen, spec: InvoiceSpec) -> None:
    middle = pen.width / 2
    pen.y = 30
    for line in (spec.supplier.name, *spec.supplier.address):
        pen.canvas.setFont(pen.bold_font if line == spec.supplier.name else pen.font, 8.5)
        pen.canvas.drawCentredString(middle, pen.height - pen.y, printable(line))
        pen.y += 11
    pen.y += 8
    if spec.issued:
        pen.text(14, f"Date: {spec.day(spec.issued)} 14:32")
        pen.y += 12
    if spec.number:
        pen.text(14, f"Receipt #: {spec.number}")
        pen.y += 14
    pen.rule(14, pen.width - 14)
    pen.y += 13
    for item in spec.items:
        pen.text(14, f"{item.quantity} x {item.description}"[:34])
        pen.text(pen.width - 14, spec.money(item.amount, symbol=False), right=True)
        pen.y += 12
    pen.rule(14, pen.width - 14, y=pen.y - 4)
    pen.y += 9
    _totals(
        pen,
        [
            ("SUBTOTAL", _amount(spec, spec.subtotal), False),
            (f"TAX {spec.tax_rate}%", _amount(spec, spec.tax), False),
            ("TOTAL", _amount(spec, spec.total), True),
            ("CASH", _amount(spec, (spec.total or Decimal(0)) + 20), False),
            ("CHANGE", spec.money(Decimal(20)), False),
        ],
        14,
        pen.width - 14,
        12,
    )


OWN: dict[str, Layout] = {
    "classic": Layout(
        "British, each label beside its value",
        _classic,
        A4,
        "Helvetica",
        9.5,
        Locale("en_GB", "GBP", "£", False, ("%d %B %Y", "%d %b %Y"), ("20",)),
        adjustable=True,
    ),
    "strip": Layout(
        "American, number and dates in a strip",
        _strip,
        LETTER,
        "Helvetica",
        10,
        Locale("en_US", "USD", "$", False, ("%B %d, %Y", "%m/%d/%Y"), ("8.25", "7", "0")),
        adjustable=True,
    ),
    "boxed": Layout(
        "American, number and date in a box",
        _boxed,
        LETTER,
        "Times-Roman",
        10.5,
        Locale("en_US", "USD", "$", False, ("%m/%d/%Y", "%b %d, %Y"), ("6.5", "8.875")),
    ),
    "german": Layout(
        "German",
        _german,
        A4,
        "Helvetica",
        9.5,
        Locale("de_DE", "EUR", "€", True, ("%d.%m.%Y",), ("19", "7")),
    ),
    "gst": Layout(
        "Indian, with two taxes",
        _gst,
        A4,
        "Times-Roman",
        10,
        Locale("en_IN", "INR", "₹", False, ("%d-%b-%Y",), ("18", "12")),
        two_taxes=True,
    ),
    "ledgerline": Layout(
        "Australian",
        _ledgerline,
        A4,
        "Helvetica",
        9,
        Locale("en_AU", "AUD", "A$", False, ("%d/%m/%Y", "%d %b %Y"), ("10",)),
    ),
    "letter": Layout(
        "American, written like a letter",
        _letter,
        LETTER,
        "Times-Roman",
        11,
        Locale("en_US", "USD", "$", False, ("%B %d, %Y",), ("5", "9.5")),
        adjustable=True,
    ),
    "receipt": Layout(
        "American till receipt",
        _receipt,
        (226.0, 420.0),
        "Courier",
        7.5,
        Locale("en_US", "USD", "$", False, ("%m/%d/%Y",), ("8.25", "6")),
    ),
}
