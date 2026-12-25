"""Four invoice layouts that imitate what ordinary suppliers send.

They are those of a small British company with a tear-off payment slip, an American
distributor's computer printout, a Spanish ruled form, and a modern page in French from
Québec with a side column.

All values are printed as the spec gives them, and what the spec leaves out stays off
the page. Order numbers, bank details and the like are made up for each supplier.
"""

from __future__ import annotations

import random
import unicodedata
import zlib
from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.utils import simpleSplit

from evaluation.drawing import Layout, Locale, Pen, printable
from evaluation.invoices import CENT, InvoiceSpec, Party

# --- Helpers -----------------------------------------------------------------


def _pages(
    heights: Sequence[float], first: float, later: float, closing: float = 0
) -> list[list[int]]:
    """Which lines go on which page. The closing part stays with the last line."""
    pages: list[list[int]] = [[]]
    used = 0.0
    for index, height in enumerate(heights):
        needed = height + (closing if index == len(heights) - 1 else 0)
        if pages[-1] and used + needed > (first if len(pages) == 1 else later):
            pages.append([])
            used = 0.0
        pages[-1].append(index)
        used += height
    return pages


def _name(
    pen: Pen, x: float, y: float, name: str, width: float, size: float = 0, bold: bool = False
) -> None:
    """A company name on one line, in smaller type if it is too long."""
    size = size or pen.body
    needed = pen.canvas.stringWidth(printable(name), pen.bold_font if bold else pen.font, size)
    pen.text(x, name, y=y, size=min(size, size * width / needed), bold=bold)


def _stack(pen: Pen, x: float, y: float, lines: Iterable[str], leading: float, **style) -> float:
    """Print lines below each other. Returns the place of the next one."""
    for line in lines:
        pen.text(x, line, y=y, **style)
        y += leading
    return y


def _row(pen: Pen, places: Iterable[float], values: Iterable[str], **style) -> None:
    """Print the cells of a row. Each one ends at its place."""
    for x, value in zip(places, values, strict=True):
        pen.text(x, value, right=True, **style)


def _day(spec: InvoiceSpec, value: date) -> str:
    """A date with the month in words has no zero in front, as in 5 Mar 2026."""
    text = spec.day(value)
    return text.lstrip("0") if " " in text else text


def _start(spec: InvoiceSpec) -> date:
    """The day to count order and delivery dates back from."""
    return spec.issued or spec.due - timedelta(days=30)


def _digits(source: random.Random, count: int) -> str:
    return str(source.randrange(10 ** (count - 1), 10**count))


def _mail(box: str, party: Party) -> str:
    """The company's first word makes the address, as in canton.example for Cantón."""
    word = unicodedata.normalize("NFKD", party.name.split()[0]).lower()
    return f"{box}@{''.join(char for char in word if char.isascii() and char.isalnum())}.example"


def _article(description: str) -> str:
    """An article number, always the same one for the same article."""
    return f"{zlib.crc32(description.encode()) % 100000:05}"


# --- Small British company with a payment slip -------------------------------


def _tearoff(pen: Pen, spec: InvoiceSpec) -> None:
    """Customer, details and supplier side by side, and a slip to cut off below."""
    extra = random.Random(spec.supplier.tax_id)
    left, right, bottom = 45.0, pen.width - 45, pen.height - 40
    reference = f"PO {_digits(extra, 5)}"
    sort_code = "-".join(_digits(extra, 2) for _ in range(3))
    account = _digits(extra, 8)
    phone = f"01632 960{extra.randrange(1000):03}"
    company = f"0{_digits(extra, 7)}"
    vat = spec.supplier.tax_id[2:]
    places = (334, 404, 452, right)

    def foot() -> None:
        address = ", ".join(spec.supplier.address)
        text = f"Company Registration No: {company}. Registered Office: {address}, United Kingdom."
        pen.text(left, text, y=pen.height - 24, size=7)

    def heads() -> None:
        pen.text(left, "Description", bold=True)
        _row(pen, places, ("Quantity", "Unit Price", "VAT", f"Amount {spec.currency}"), bold=True)
        pen.rule(left, right, pen.y + 6)
        pen.y += 19

    # Two dots for a logo.
    pen.canvas.setFillColorRGB(0.12, 0.42, 0.52)
    pen.canvas.circle(right - 40, pen.height - 62, 20, stroke=0, fill=1)
    pen.canvas.setFillColorRGB(0.95, 0.65, 0.2)
    pen.canvas.circle(right - 16, pen.height - 62, 16, stroke=0, fill=1)
    pen.canvas.setFillGray(0)

    pen.text(left, "INVOICE", y=112, size=22)
    if spec.customer:
        _name(pen, left, 146, spec.customer.name, 200)
        _stack(pen, left, 159, spec.customer.address, 13)
    y = 146.0
    for label, value in (
        ("Invoice Date", spec.issued and _day(spec, spec.issued)),
        ("Invoice Number", spec.number),
        ("Reference", reference),
        ("VAT Number", f"GB {vat[:3]} {vat[3:7]} {vat[7:]}"),
    ):
        if value:
            pen.text(258, label, y=y, bold=True)
            pen.text(258, value, y=y + 12)
            y += 30
    _name(pen, 366, 146, spec.supplier.name, right - 366)
    y = _stack(pen, 366, 159, spec.supplier.address, 13)
    _stack(pen, 366, y + 6, (phone, spec.supplier.email), 13)

    pen.y = 292.0
    pages = _pages([18.0] * len(spec.items), bottom - 311, bottom - 69, closing=310)
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
        foot()
        heads()
        pen.canvas.setStrokeGray(0.8)
        for item in (spec.items[index] for index in lines):
            pen.text(left, item.description)
            values = (
                f"{item.quantity:.2f}",
                spec.money(item.unit_price, symbol=False),
                f"{spec.tax_rate}%",
                spec.money(item.amount, symbol=False),
            )
            _row(pen, places, values)
            pen.rule(left, right, pen.y + 5.5)
            pen.y += 18
        pen.canvas.setStrokeGray(0)

    pen.y += 3
    for label, amount, bold in (
        ("Subtotal", spec.subtotal, False),
        (f"TOTAL VAT {spec.tax_rate}%", spec.tax, False),
        (f"TOTAL {spec.currency}", spec.total, True),
    ):
        if amount is not None:
            if bold:
                pen.rule(334, right, pen.y - 11)
                pen.y += 2
            _row(pen, (452, right), (label, spec.money(amount, symbol=False)), bold=bold)
            pen.y += 17
    pen.text(left, f"Due Date: {_day(spec, spec.due)}", y=pen.y + 14, bold=True)
    terms = (
        f"Please pay by bank transfer. Sort code {sort_code}, account number {account}.",
        "Use the invoice number as your payment reference.",
        "We may claim interest on late payments under the Late Payment of Commercial Debts "
        "(Interest) Act 1998.",
    )
    _stack(pen, left, pen.y + 28, terms, 12, size=8)

    top = pen.height - 200
    pen.canvas.setDash(4, 3)
    pen.rule(20, pen.width - 20, top)
    pen.canvas.setDash()
    pen.text(left, "PAYMENT ADVICE", y=top + 34, size=16)
    pen.text(left, "To:", y=top + 60)
    _name(pen, 67, top + 60, spec.supplier.name, 218)
    _stack(pen, 67, top + 73, spec.supplier.address, 13)
    y = top + 30
    for group in (
        (("Customer", spec.customer and spec.customer.name), ("Invoice Number", spec.number)),
        (
            ("Amount Due", None if spec.total is None else spec.money(spec.total, symbol=False)),
            ("Due Date", _day(spec, spec.due)),
        ),
        (("Amount Enclosed", " "),),  # for the customer to fill in
    ):
        group = [(label, value) for label, value in group if value]
        for label, value in group:
            pen.text(300, label, y=y, bold=True)
            _name(pen, 386, y, value, right - 386)
            y += 15
        if group:
            pen.rule(300, right, y - 9)
            y += 7
    pen.text(386, "Enter the amount you are paying above", y=y - 6, size=7)


# --- American distributor's printout -----------------------------------------


# Units of sale. Everything else is sold by the piece.
GOODS = {
    "Copier paper A4, 80 gsm": "BX",
    "Packing tape, 50 m": "RL",
    "Safety gloves, pair": "PR",
    "Coffee beans, 1 kg": "BG",
}
SERVICES = {
    "Consulting services": "HR",
    "Annual software licence": "YR",
    "Site survey": "JB",
    "Cloud hosting, monthly": "MO",
    "Freight handling": "LT",
    "Translation, per page": "PG",
}


def _printout(pen: Pen, spec: InvoiceSpec) -> None:
    """Typewriter type in fixed columns. Every page repeats the heading."""
    extra = random.Random(spec.supplier.tax_id)
    supplier = [line.upper() for line in (spec.supplier.name, *spec.supplier.address)]
    area = extra.randrange(201, 990)
    phone, fax = (f"({area}) 555-0{extra.randrange(100, 200)}" for _ in range(2))
    account, box = _digits(extra, 6), _digits(extra, 5)
    shipped = _start(spec) - timedelta(days=extra.randint(1, 4))
    ordered = shipped - timedelta(days=extra.randint(2, 9))
    federal = spec.supplier.tax_id[2:]

    def at(column: float) -> float:
        return 36 + column * 5.4

    def day(value: date) -> str:
        return spec.day(value).upper()

    def dashes(y: float, first: int = 0, last: int = 100) -> None:
        pen.text(at(first), "-" * (last - first), y=y)

    order = (
        (0, "ORDER NO.", f"S{_digits(extra, 7)}"),
        (12, "ORDER DATE", day(ordered)),
        (25, "CUSTOMER P.O.", _digits(extra, 10)),
        (41, "SHIP DATE", day(shipped)),
        (53, "SHIP VIA", extra.choice(("OUR TRUCK", "BEST WAY", "MOTOR FRT", "WILL CALL"))),
        (65, "SLSM", f"{extra.randrange(1, 60):03}"),
        (72, "TERMS", "NET 30 DAYS"),
        (87, "DUE DATE", day(spec.due)),
    )
    columns = (  # place, heading, ends there instead of starting there
        (3, "LN", True),
        (12, "ORDERED", True),
        (21, "SHIPPED", True),
        (26, "B/O", True),
        (28, "UM", False),
        (32, "ITEM NUMBER / DESCRIPTION", False),
        (85, "UNIT PRICE", True),
        (100, "AMOUNT", True),
    )
    # Now and then some pieces of an order come later. The bill is for the shipped ones.
    waiting = [
        extra.randint(1, 6)
        if item.quantity > 1 and item.description not in SERVICES and extra.random() < 0.1
        else 0
        for item in spec.items
    ]

    def heading(page: int, pages: int) -> None:
        pen.text(at(0), supplier[0], y=46, size=12, bold=True)
        _stack(pen, at(0), 58, (*supplier[1:], f"PHONE {phone}  FAX {fax}"), 11)
        pen.text(at(100), "INVOICE", y=46, size=15, bold=True, right=True)
        y = 66.0
        for label, value in (
            ("INVOICE NO.", spec.number),
            ("INVOICE DATE", spec.issued and day(spec.issued)),
            ("CUSTOMER NO.", spec.customer and account),
            ("CURRENCY", spec.currency),
            ("PAGE", f"{page} OF {pages}"),
        ):
            pen.text(at(67), label, y=y)
            if value:
                pen.text(at(82), value, y=y, bold=label == "INVOICE NO.")
            y += 11
        customer = spec.customer and (spec.customer.name, *spec.customer.address)
        for column, label in ((0, "SOLD TO:"), (50, "SHIP TO:")):
            pen.text(at(column), label, y=136)
            _stack(pen, at(column + 3), 147, (line.upper() for line in customer or ()), 11)
        dashes(198)
        for row, y in ((1, 208), (2, 219)):
            for cell in order:
                pen.text(at(cell[0]), cell[row], y=y)
        dashes(229)
        for column, label, right in columns:
            pen.text(at(column), label, y=239, right=right)
        dashes(249)

    pages = _pages([25.0] * len(spec.items), 380, 380)
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
        heading(page, len(pages))
        pen.y = 262.0
        for index in lines:
            item = spec.items[index]
            initials = "".join(word[0] for word in item.description.split()[:3]).upper()
            values = (
                str(index + 1),
                str(item.quantity + waiting[index]),
                str(item.quantity),
                str(waiting[index]),
                SERVICES.get(item.description) or GOODS.get(item.description, "EA"),
                f"{initials}-{_article(item.description)}",
                spec.money(item.unit_price, symbol=False),
                spec.money(item.amount, symbol=False),
            )
            for (column, _, right), value in zip(columns, values, strict=True):
                pen.text(at(column), value, right=right)
            pen.text(at(32), item.description, y=pen.y + 11)
            pen.y += 25
        dashes(652)
        if page < len(pages):
            pen.text(at(100), f"*** CONTINUED ON PAGE {page + 1} ***", y=664, right=True)

    pen.text(at(0), "REMIT TO:", y=664)
    _stack(pen, at(10), 664, (supplier[0], f"P.O. BOX {box}", supplier[-1]), 11)
    terms = (
        "CLAIMS MUST BE MADE WITHIN 10 DAYS OF RECEIPT.",
        "RETURNS NEED PRIOR APPROVAL. 15% RESTOCKING FEE.",
        "1.5% PER MONTH IS CHARGED ON PAST DUE BALANCES.",
        f"FEDERAL TAX ID {federal[:2]}-{federal[2:]}",
    )
    _stack(pen, at(0), 708, terms, 11)
    pen.y = 664.0
    for label, amount, sign in (
        ("MERCHANDISE TOTAL", spec.subtotal, ""),
        ("LESS DISCOUNT", spec.discount or None, "-"),
        ("FREIGHT", spec.shipping or None, ""),
        (f"SALES TAX {spec.tax_rate}%", spec.tax, ""),
    ):
        if amount is not None:
            pen.text(at(60), label)
            # Printouts put the minus behind the amount.
            pen.text(at(100 + len(sign)), spec.money(amount, symbol=False) + sign, right=True)
            pen.y += 11
    if spec.total is not None:
        dashes(pen.y - 1, 86, 100)
        pen.text(at(60), "INVOICE TOTAL", y=pen.y + 10, bold=True)
        pen.text(at(100), spec.money(spec.total), y=pen.y + 10, bold=True, right=True)


# --- Spanish ruled form ------------------------------------------------------


def _factura(pen: Pen, spec: InvoiceSpec) -> None:
    """Everything in ruled boxes, with the totals in a row along the bottom."""
    extra = random.Random(spec.supplier.tax_id)
    left, right = 42.0, pen.width - 42
    delivered = _start(spec) - timedelta(days=extra.randint(1, 6))
    note = f"Albarán {_digits(extra, 4)} de {spec.day(delivered)}. Su pedido {_digits(extra, 6)}"
    account = f"430{_digits(extra, 5)}"
    phone = " ".join((f"9{_digits(extra, 2)}", *(_digits(extra, 2) for _ in range(3))))
    mail = _mail("administracion", spec.supplier)
    iban = f"ES{_digits(extra, 22)}"
    iban = " ".join(iban[start : start + 4] for start in range(0, len(iban), 4))
    register = (
        f"Inscrita en el Registro Mercantil de {spec.supplier.address[-1].partition(',')[0]}, "
        f"Tomo {_digits(extra, 4)}, Folio {_digits(extra, 2)}, Hoja {_digits(extra, 5)}, "
        "Inscripción 1ª"
    )
    base, tax = (
        None if amount is None else spec.money(amount, symbol=False)
        for amount in (spec.subtotal, spec.tax)
    )
    details = (  # heading, left edge, right edge, value
        ("Nº FACTURA", left, 130, spec.number),
        ("FECHA", 130, 200, spec.issued and spec.day(spec.issued)),
        ("Nº CLIENTE", 200, 270, spec.customer and account),
        ("FORMA DE PAGO", 270, 405, "Transferencia 30 días"),
        ("VENCIMIENTO", 405, 485, spec.day(spec.due)),
        ("DIVISA", 485, right, spec.currency),
    )
    columns = (
        ("REF.", left, 94, None),
        ("CONCEPTO", 94, 304, None),
        ("CANTIDAD", 304, 362, None),
        ("PRECIO", 362, 428, None),
        ("% DTO.", 428, 470, None),
        ("IMPORTE", 470, right, None),
    )
    totals = (
        ("BASE IMPONIBLE", left, 150, base),
        ("% IVA", 150, 200, tax and str(spec.tax_rate)),
        ("CUOTA IVA", 200, 290, tax),
        ("% R.E.", 290, 335, None),
        ("CUOTA R.E.", 335, 405, None),
        ("TOTAL FACTURA", 405, right, None if spec.total is None else spec.money(spec.total)),
    )

    def tax_number(party: Party) -> str:
        return f"C.I.F. {'A' if 'S.A' in party.name else 'B'}{party.tax_id[2:10]}"

    def grid(cells: Iterable[tuple], top: float, bottom: float) -> None:
        pen.canvas.setLineWidth(0.6)
        pen.canvas.setFillGray(0.87)
        pen.canvas.rect(left, pen.height - top - 15, right - left, 15, fill=1)
        pen.canvas.setFillGray(0)
        pen.canvas.rect(left, pen.height - bottom, right - left, bottom - top)
        pen.canvas.setFont(pen.bold_font, 8)
        for heading, start, end, _ in cells:
            pen.canvas.line(end, pen.height - top, end, pen.height - bottom)
            pen.canvas.drawCentredString((start + end) / 2, pen.height - top - 10.5, heading)

    def fill(cells: Iterable[tuple], y: float, size: float) -> None:
        for heading, start, end, value in cells:
            if value:
                # The invoice number and the total stand out.
                pen.canvas.setFont(pen.bold_font if "FACTURA" in heading else pen.font, size)
                pen.canvas.drawCentredString((start + end) / 2, pen.height - y, value)

    def form(page: int, pages: int) -> None:
        supplier, customer = spec.supplier, spec.customer
        _name(pen, left, 56, supplier.name, 262, 16, bold=True)
        lines = (*supplier.address, f"Tel. {phone}", mail, tax_number(supplier))
        _stack(pen, left, 71, lines, 12.5)
        pen.canvas.setLineWidth(0.6)
        pen.canvas.rect(322, pen.height - 128, right - 322, 88)
        pen.text(330, "CLIENTE", y=53, size=8, bold=True)
        if customer:
            _name(pen, 330, 69, customer.name, right - 338, 11, bold=True)
            _stack(pen, 330, 83, (*customer.address, tax_number(customer)), 12.5)
        pen.text(left, "FACTURA", y=157, size=15, bold=True)
        pen.text(right, f"Hoja {page} de {pages}", y=157, right=True)
        grid(details, 166, 202)
        fill(details, 195, 10)
        grid(columns, 212, 640)
        grid(totals, 652, 692)
        # Upwards along the edge of the paper.
        pen.canvas.saveState()
        pen.canvas.translate(27, pen.height - 640)
        pen.canvas.rotate(90)
        pen.canvas.setFont(pen.font, 6.5)
        pen.canvas.drawString(0, 0, printable(register))
        pen.canvas.restoreState()

    def carry(label: str, amount: Decimal) -> None:
        _row(pen, (298, right - 5), (label, spec.money(amount, symbol=False)))

    pages = _pages([16.0] * len(spec.items), 345, 360)
    printed = Decimal(0)
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
        form(page, len(pages))
        pen.y = 242.0
        if page == 1:
            pen.text(99, note, size=9)
        else:
            carry("Suma anterior", printed)
        pen.y += 17
        for item in (spec.items[index] for index in lines):
            pen.text(47, _article(item.description))
            pen.text(99, item.description)
            values = (
                f"{item.quantity:.2f}".replace(".", ","),
                spec.money(item.unit_price, symbol=False),
                "0,00",
                spec.money(item.amount, symbol=False),
            )
            _row(pen, (357, 423, 465, right - 5), values)
            printed += item.amount
            pen.y += 16
        if page < len(pages):
            pen.y = 632.0
            carry("Suma y sigue", printed)

    fill(totals, 684, 11)
    pen.text(left, f"Rogamos realicen el pago en la cuenta {iban}", y=710)
    pen.text(left, "indicando el número de factura.", y=722)
    legal = (
        "De conformidad con el Reglamento (UE) 2016/679 y la Ley Orgánica 3/2018, le informamos "
        "de que sus datos se tratan con la única finalidad de gestionar la relación comercial. "
        "Puede ejercer sus derechos escribiendo a la dirección que figura en esta factura."
    )
    _stack(pen, left, 760, simpleSplit(legal, pen.font, 7, right - left), 8.5, size=7)


# --- Modern page in French, with a side column -------------------------------


FRENCH_MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
HARD_SPACE = "\u00a0"


def _sidebar(pen: Pen, spec: InvoiceSpec) -> None:
    """Number, dates and bank account in a tinted column, the rest beside it."""
    extra = random.Random(spec.supplier.tax_id)
    accent = (0.45, 0.16, 0.24)
    edge, left, right, bottom = 188.0, 212.0, pen.width - 36, pen.height - 60
    phone = f"{extra.choice((418, 438, 450, 514, 819))} 555-0{extra.randrange(100, 200)}"
    mail = _mail("facturation", spec.supplier)
    purchase, account = f"BC-{_digits(extra, 5)}", _digits(extra, 5)
    bank = (
        f"Institution {_digits(extra, 3)}",
        f"Transit {_digits(extra, 5)}",
        f"Compte {_digits(extra, 7)}",
    )
    registered = (
        f"TPS {spec.supplier.tax_id[2:]} RT0001",
        f"TVQ {_digits(extra, 10)} TQ0001",
        f"NEQ 11{_digits(extra, 8)}",
    )
    places = (356, 428, 466, right)

    def money(value: Decimal) -> str:
        amount = spec.money(value, symbol=False).replace(".", HARD_SPACE)
        return f"{amount}{HARD_SPACE}{spec.symbol}"

    def column(page: int, pages: int) -> None:
        pen.canvas.setFillColorRGB(0.955, 0.93, 0.915)
        pen.canvas.rect(0, 0, edge, pen.height, stroke=0, fill=1)
        pen.canvas.setFillColorRGB(*accent)
        pen.text(30, "Facture", y=62, size=23)
        pen.canvas.setFillGray(0)
        y = 96.0
        for label, value in (
            ("Numéro", spec.number),
            ("Date de facturation", spec.issued and _day(spec, spec.issued)),
            ("Échéance", _day(spec, spec.due)),
            ("N° de client", spec.customer and account),
            ("Votre bon de commande", purchase),
            ("Conditions", "Net 30 jours"),
            ("Page", f"{page} de {pages}" if pages > 1 else None),
        ):
            if value:
                pen.text(30, label, y=y, size=7.5)
                pen.text(30, value, y=y + 13, bold=True)
                y += 34
        pen.text(30, "Paiement par virement", y=pen.height - 160, size=7.5)
        _stack(pen, 30, pen.height - 146, bank, 12, size=8.5)
        pen.text(30, "Numéros d'inscription", y=pen.height - 92, size=7.5)
        _stack(pen, 30, pen.height - 78, registered, 12, size=8.5)

    def heads() -> None:
        pen.rule(left, right, pen.y - 13)
        pen.text(left, "Description", size=8.5, bold=True)
        _row(pen, places, ("Taxes", "Prix unitaire", "Qté", "Montant"), size=8.5, bold=True)
        pen.rule(left, right, pen.y + 7)
        pen.y += 24

    # The federal tax is 5 of the 14.975 percent. The rest is the tax of Québec.
    federal = provincial = None
    if spec.tax is not None:
        federal = (spec.tax * 5 / spec.tax_rate).quantize(CENT, ROUND_HALF_UP)
        provincial = spec.tax - federal
    totals = [
        ("Sous-total", spec.subtotal),
        ("Rabais", -spec.discount or None),
        ("Livraison", spec.shipping or None),
        ("TPS (5 %)", federal),
        ("TVQ (9,975 %)", provincial),
        ("Total", spec.total),
        ("Montant payé", None if spec.total is None else Decimal(0)),
    ]
    totals = [(label, amount) for label, amount in totals if amount is not None]

    wrapped = [simpleSplit(item.description, pen.font, pen.body, 100) for item in spec.items]
    heights = [6 + 12.0 * len(lines) for lines in wrapped]
    pages = _pages(heights, bottom - 250, bottom - 86, closing=18 * len(totals) + 90)
    for page, lines in enumerate(pages, 1):
        if page > 1:
            pen.next_page()
        column(page, len(pages))
        pen.y = 62.0
        if page == 1:
            pen.canvas.setFillColorRGB(*accent)
            _name(pen, left, 62, spec.supplier.name, right - left, 17, bold=True)
            pen.canvas.setFillGray(0)
            contact = (", ".join(spec.supplier.address), f"{phone}  |  {mail}")
            _stack(pen, left, 77, contact, 12, size=8.5)
            if spec.customer:
                pen.text(left, "Facturé à", y=126, size=7.5)
                _name(pen, left, 140, spec.customer.name, right - left, 11, bold=True)
                _stack(pen, left, 154, spec.customer.address, 12.5)
            pen.y = 226.0
        heads()
        for index in lines:
            item = spec.items[index]
            _stack(pen, left, pen.y, wrapped[index], 12)
            _row(pen, places[:1], ("TPS TVQ",), size=8)
            values = (money(item.unit_price), str(item.quantity), money(item.amount))
            _row(pen, places[1:], values)
            pen.y += heights[index]

    pen.rule(left, right, pen.y - 7)
    pen.y += 9
    pen.canvas.setStrokeGray(0.8)
    for label, amount in totals:
        pen.text(left, label)
        pen.text(right, money(amount), right=True)
        pen.rule(left, right, pen.y + 6)
        pen.y += 18
    if spec.total is not None:
        pen.canvas.setFillColorRGB(*accent)
        pen.canvas.rect(left, pen.height - pen.y - 20, right - left, 26, stroke=0, fill=1)
        pen.canvas.setFillGray(1)
        pen.text(left + 8, f"Montant dû ({spec.currency})", y=pen.y + 11, size=11, bold=True)
        pen.text(right - 8, money(spec.total), y=pen.y + 11, size=11, bold=True, right=True)
        pen.canvas.setFillGray(0)
        pen.y += 26
    notes = (
        f"Tous les montants sont en dollars canadiens ({spec.currency}).",
        "Des intérêts de 1,5 % par mois (19,56 % par an) s'appliquent aux soldes en retard.",
        "Merci de votre confiance!",
    )
    _stack(pen, left, pen.y + 14, notes, 12, size=8.5)


OTHERS_1: dict[str, Layout] = {
    "tearoff": Layout(
        title="British, with a payment slip to tear off",
        draw=_tearoff,
        size=A4,
        font="Helvetica",
        body=9,
        locale=Locale("en_GB", "GBP", "£", False, ("%d %b %Y", "%d/%m/%Y"), ("20",)),
        adjustable=False,
    ),
    "printout": Layout(
        title="American, printed by an old computer",
        draw=_printout,
        size=LETTER,
        font="Courier",
        body=9,
        locale=Locale("en_US", "USD", "$", False, ("%m/%d/%y", "%d-%b-%y"), ("6", "7.25", "9.25")),
        adjustable=True,
    ),
    "factura": Layout(
        title="Spanish, in ruled boxes",
        draw=_factura,
        size=A4,
        font="Times-Roman",
        body=10,
        locale=Locale("es_ES", "EUR", "€", True, ("%d/%m/%Y", "%d-%m-%Y"), ("21", "10")),
        adjustable=False,
    ),
    "sidebar": Layout(
        title="Canadian, in French, with a column at the side",
        draw=_sidebar,
        size=LETTER,
        font="Helvetica",
        body=9.5,
        locale=Locale(
            "fr_CA", "CAD", "$", True, ("%Y-%m-%d", "%d %B %Y"), ("14.975",), FRENCH_MONTHS
        ),
        adjustable=True,
        two_taxes=True,
    ),
}
