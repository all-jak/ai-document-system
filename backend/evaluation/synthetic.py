"""Make invoices whose correct answers are known, and print, scan or list them.

Every document is described by an :class:`InvoiceSpec`, which is both what is drawn and the
label the evaluation scores against. The same seed always gives the same invoice.
"""

from __future__ import annotations

import csv
import io
import random
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import cv2
import numpy as np
import openpyxl
import pypdfium2 as pdfium
import xlwt
from faker import Faker
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from evaluation.drawing import Pen
from evaluation.invoices import CENT, InvoiceSpec, Item, Party
from evaluation.layouts import LAYOUTS

PRODUCTS = [
    ("Copier paper A4, 80 gsm", "24.90"),
    ("Toner cartridge, black", "89.00"),
    ("Ergonomic desk chair", "312.50"),
    ("Network switch, 24 port", "449.00"),
    ("Consulting services", "145.00"),
    ("Annual software licence", "1290.00"),
    ("Stainless steel bolts M8", "0.42"),
    ("Packing tape, 50 m", "3.15"),
    ("LED panel light", "57.80"),
    ("Safety gloves, pair", "6.75"),
    ("Hydraulic hose assembly", "128.40"),
    ("Site survey", "650.00"),
    ("Cloud hosting, monthly", "219.99"),
    ("Printed brochures", "0.89"),
    ("Coffee beans, 1 kg", "18.60"),
    ("Laptop docking station", "174.00"),
    ("Freight handling", "95.00"),
    ("Industrial shelving unit", "268.00"),
    ("Cleaning supplies", "42.35"),
    ("Translation, per page", "31.20"),
]


def _party(fake: Faker) -> Party:
    name = fake.company().replace(",", "").replace(" und ", " & ")
    if not any(name.endswith(end) for end in ("Ltd", "PLC", "Inc", "LLC", "GmbH", "AG", "KG")):
        name = f"{name} {fake.random_element(('Ltd', 'Inc', 'LLC'))}" if "." not in name else name
    domain = "".join(char for char in name.split()[0].lower() if char.isascii() and char.isalnum())
    address = tuple(line.strip() for line in fake.address().splitlines() if line.strip())[:3]
    return Party(
        name=name,
        address=address,
        email=f"accounts@{domain or 'example'}.example",
        phone=fake.numerify("+## ### ### ####"),
        tax_id=fake.bothify("??#########").upper(),
    )


def make_spec(
    seed: int,
    template: str,
    *,
    lines: int | None = None,
    omit: Sequence[str] = (),
    fault: str | None = None,
) -> InvoiceSpec:
    """Describe one random but internally consistent invoice.

    ``omit`` leaves fields off the page. ``fault`` breaks the arithmetic in one known way:
    the amount of a ``line``, the ``sum`` of the lines, the ``tax`` or the ``total``. Everything
    else fits the wrong figure. Where no tax is charged there is none to get wrong.
    """
    rng = random.Random(f"{template}:{seed}")
    layout = LAYOUTS[template]
    locale = layout.locale
    fake = Faker(locale.faker)
    fake.seed_instance(rng.randrange(2**31))

    count = lines or rng.randint(1, 7)
    items = []
    for name, price in rng.sample(PRODUCTS, k=min(count, len(PRODUCTS))) + [
        rng.choice(PRODUCTS) for _ in range(count - len(PRODUCTS))
    ]:
        unit = (Decimal(price) * Decimal(rng.randint(80, 130)) / 100).quantize(CENT)
        quantity = Decimal(rng.choice((1, 1, 2, 3, 4, 5, 8, 10, 12, 25, 40)))
        items.append(Item(name, quantity, unit, (quantity * unit).quantize(CENT, ROUND_HALF_UP)))

    expected: set[str] = set()
    if fault == "line":
        broken = items[0]
        items[0] = replace(broken, amount=broken.amount + Decimal("10.00"))
        expected.add("line_amount_mismatch")
    subtotal = sum((item.amount for item in items), Decimal(0))
    if fault == "sum":
        subtotal += Decimal("25.00")
        expected.add("line_sum_mismatch")
    discount = (
        (subtotal * Decimal("0.05")).quantize(CENT)
        if layout.adjustable and rng.random() < 0.25
        else Decimal(0)
    )
    shipping = Decimal(rng.choice((0, 0, 0, 12, 25))) if layout.adjustable else Decimal(0)
    rate = Decimal(rng.choice(locale.tax_rates))
    tax = ((subtotal - discount) * rate / 100).quantize(CENT, ROUND_HALF_UP)
    if fault == "tax" and tax:
        # Too much, whether or not discount and shipping are taxed as well.
        tax += (tax / 10 + shipping * rate / 100 + 1).quantize(CENT)
        expected.add("tax_mismatch")
    total = subtotal - discount + tax + shipping
    if fault == "total":
        total += Decimal(rng.choice(("9.00", "-9.00", "100.00")))
        expected.add("total_mismatch")

    issued = date(2026, 1, 1) + timedelta(days=rng.randrange(300))
    number = rng.choice(
        (
            f"INV-{rng.randrange(1000, 99999)}",
            f"{issued:%Y}-{rng.randrange(100, 9999):04}",
            f"{rng.choice('ABCDEFGH')}{rng.randrange(10**5, 10**7)}",
            str(rng.randrange(10**4, 10**8)),
        )
    )
    receipt = template == "receipt"
    return InvoiceSpec(
        template=template,
        number=None if "invoice_number" in omit else number,
        issued=None if "invoice_date" in omit else issued,
        due=issued + timedelta(days=30),
        supplier=_party(fake),
        customer=None if receipt or "customer_name" in omit else _party(fake),
        currency=locale.currency,
        symbol=locale.symbol,
        items=tuple(items),
        tax_rate=rate,
        subtotal=None if "subtotal" in omit else subtotal,
        tax=None if "tax" in omit or rate == 0 else tax,
        total=None if "total" in omit else total,
        discount=discount,
        shipping=shipping,
        comma_decimals=locale.comma_decimals,
        date_format=rng.choice(locale.date_formats),
        months=locale.months,
        document_type="receipt" if receipt else "invoice",
        expected_issues=frozenset(expected),
    )


def write_pdf(specs: Sequence[InvoiceSpec], target: Path | io.BytesIO) -> None:
    """Draw one or many invoices into a single PDF with a real text layer."""
    canvas = Canvas(str(target) if isinstance(target, Path) else target, invariant=True)
    for spec in specs:
        layout = LAYOUTS[spec.template]
        layout.draw(Pen(canvas, layout.size, layout.font, layout.body), spec)
        canvas.showPage()
    canvas.save()


# --- Scans, photographs and spreadsheets -------------------------------------


def render(specs: Sequence[InvoiceSpec], dpi: int = 200) -> list[Image.Image]:
    """The pages of the PDF as clean images."""
    buffer = io.BytesIO()
    write_pdf(specs, buffer)
    with pdfium.PdfDocument(buffer.getvalue()) as document:
        return [page.render(scale=dpi / 72).to_pil().convert("RGB") for page in document]


def degrade(image: Image.Image, seed: int, level: str = "scan") -> Image.Image:
    """Make a clean page look scanned (``scan``) or badly photographed (``poor``)."""
    rng = np.random.default_rng(seed)
    pixels = np.asarray(image).astype(np.float32)
    height, width = pixels.shape[:2]
    poor = level == "poor"

    angle = rng.uniform(-3.0, 3.0) if poor else rng.uniform(-0.8, 0.8)
    turn = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
    pixels = cv2.warpAffine(pixels, turn, (width, height), borderValue=(255, 255, 255))
    if poor:
        shade = np.linspace(rng.uniform(0.5, 0.7), 1.0, width, dtype=np.float32)
        pixels *= shade[None, :, None]
        pixels = 90 + pixels * (rng.uniform(0.5, 0.62))
    pixels = cv2.GaussianBlur(
        pixels, (0, 0), rng.uniform(1.0, 1.5) if poor else rng.uniform(0.4, 0.8)
    )
    pixels += rng.normal(0, 9 if poor else 4, (height, width, 1)).astype(np.float32)
    noisy = np.clip(pixels, 0, 255).astype(np.uint8)
    _, encoded = cv2.imencode(
        ".jpg", noisy[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 45 if poor else 75]
    )
    return Image.fromarray(cv2.imdecode(encoded, cv2.IMREAD_COLOR)[:, :, ::-1])


def write_scan(images: Sequence[Image.Image], target: Path, dpi: int = 200) -> None:
    """Save page images as a scanned PDF, a multi-page TIFF, a JPG or a PNG."""
    first, rest = images[0], list(images[1:])
    match target.suffix.lower():
        case ".pdf":
            first.save(target, "PDF", resolution=dpi, save_all=True, append_images=rest)
        case ".tif" | ".tiff":
            first.save(
                target,
                "TIFF",
                compression="tiff_lzw",
                dpi=(dpi, dpi),
                save_all=True,
                append_images=rest,
            )
        case ".jpg" | ".jpeg":
            first.save(target, "JPEG", quality=82, dpi=(dpi, dpi))
        case _:
            first.save(target, dpi=(dpi, dpi))


LEDGER_COLUMNS = (
    "Invoice No",
    "Invoice Date",
    "Supplier",
    "Customer",
    "Currency",
    "Net Amount",
    "VAT",
    "Gross Amount",
)


def _ledger_rows(specs: Sequence[InvoiceSpec]) -> list[list[object]]:
    return [
        [
            spec.number,
            spec.issued,
            spec.supplier.name,
            spec.customer.name if spec.customer else None,
            spec.currency,
            spec.net,
            spec.tax,
            spec.total,
        ]
        for spec in specs
    ]


def write_ledger(specs: Sequence[InvoiceSpec], target: Path, title: bool = True) -> None:
    """Write a register with one invoice per row as XLSX, XLS or CSV."""
    rows = _ledger_rows(specs)
    match target.suffix.lower():
        case ".xlsx":
            book = openpyxl.Workbook()
            sheet = book.active
            sheet.title = "Purchase ledger"
            if title:
                sheet.append(["Purchase ledger 2026"])
                sheet.append([])
            sheet.append(LEDGER_COLUMNS)
            for row in rows:
                sheet.append([float(cell) if isinstance(cell, Decimal) else cell for cell in row])
            sheet.append(
                [None] * 4 + ["Total"] + [None, None, float(sum(s.total or 0 for s in specs))]
            )
            book.create_sheet("Notes").append(["Prepared by accounts payable"])
            book.save(target)
        case ".xls":
            legacy = xlwt.Workbook()
            sheet = legacy.add_sheet("Ledger")
            dated = xlwt.easyxf(num_format_str="YYYY-MM-DD")
            for column, name in enumerate(LEDGER_COLUMNS):
                sheet.write(0, column, name)
            for index, row in enumerate(rows, 1):
                for column, cell in enumerate(row):
                    if isinstance(cell, date):
                        sheet.write(index, column, cell, dated)
                    elif cell is not None:
                        sheet.write(
                            index, column, float(cell) if isinstance(cell, Decimal) else cell
                        )
            legacy.save(str(target))
        case _:
            with target.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(LEDGER_COLUMNS)
                writer.writerows([["" if cell is None else cell for cell in row] for row in rows])


def write_form(spec: InvoiceSpec, target: Path) -> None:
    """Write a workbook laid out like a printed invoice, one invoice per sheet."""
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Invoice"
    sheet["A1"] = spec.supplier.name
    for offset, line in enumerate(spec.supplier.address):
        sheet.cell(2 + offset, 1, line)
    sheet["D1"] = "INVOICE"
    sheet["D3"], sheet["E3"] = "Invoice number", spec.number
    sheet["D4"], sheet["E4"] = "Invoice date", spec.issued
    sheet["A7"] = "Bill to"
    if spec.customer:
        for offset, line in enumerate((spec.customer.name, *spec.customer.address)):
            sheet.cell(8 + offset, 1, line)
    row = 14
    for column, name in enumerate(("Description", "Qty", "Unit price", "Amount"), 1):
        sheet.cell(row, column, name)
    for item in spec.items:
        row += 1
        for column, value in enumerate(
            (item.description, item.quantity, item.unit_price, item.amount), 1
        ):
            sheet.cell(row, column, float(value) if isinstance(value, Decimal) else value)
    for label, value in (
        ("Subtotal", spec.subtotal),
        ("Discount", spec.discount or None),
        ("Shipping", spec.shipping or None),
        (f"Tax {spec.tax_rate}%", spec.tax),
        ("Total", spec.total),
    ):
        if value is not None:
            row += 1
            sheet.cell(row, 3, label)
            sheet.cell(row, 4, float(value))
    sheet.cell(row + 1, 3, "Currency")
    sheet.cell(row + 1, 4, spec.currency)
    book.save(target)
