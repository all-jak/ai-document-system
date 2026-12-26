"""The files that are sent to the system, and what is known to be in them.

Whatever is made up here comes from numbered seeds, so the same number always gives the same
files. Prompts are tried out on seeds below 1,000 of the known layouts and on the ``train`` and
``validation`` parts of the public sets. None of the files below are among those, and nobody
looks at the unseen layouts before the measurement.
"""

from __future__ import annotations

import io
import itertools
import json
import struct
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from evaluation import public_dataset
from evaluation.invoices import InvoiceSpec
from evaluation.labels import public_invoice, public_layout, public_receipt
from evaluation.layouts import KNOWN, LAYOUTS, UNSEEN
from evaluation.synthetic import (
    degrade,
    make_spec,
    render,
    write_form,
    write_ledger,
    write_pdf,
    write_scan,
)

type Label = dict[str, Any]

FIRST_SEED = 30_000
SCAN_DPI = 200
PHOTO_DPI = 150
PRINTED = tuple(name for name in LAYOUTS if name != "receipt")
"""Every layout but the till receipt, whose pages have a size of their own."""


@dataclass(frozen=True)
class Case:
    path: Path
    labels: list[Label]
    """One for each invoice in the file, in the order of the file."""
    printed: list[list[str]] | None = None
    """The words of each page, where they are known and have to be recognised."""
    layout: str = ""
    """The only layout in the file, if results are wanted for each layout."""


@dataclass(frozen=True)
class Group:
    title: str
    cases: list[Case]
    complete: bool = True
    """Whether the labels say everything about the page, so that what is missing or wrong
    there is known too."""


@dataclass(frozen=True)
class Size:
    """How much is measured. Most invoices cost a question to the AI model."""

    unseen: tuple[int, int, int] = (8, 4, 4)
    """Invoices of each layout that was kept aside: digital, scanned and photographed."""
    known: tuple[int, int, int] = (2, 1, 1)
    forms: int = 16
    public: tuple[int, int, int] = (26, 50, 100)
    """Published invoices, made-up invoices and receipts."""
    compared: tuple[tuple[int, int], ...] = ((120, 6), (24, 2), (60, 4))
    """Of each comparison, the invoices of the first file and those only the second one has."""
    twice: int = 20
    single: int = 12
    """How often it is measured how long one file takes, for each kind of file."""
    long_pdf: int = 945
    """Invoices in the PDF of a thousand pages. None if it is left out."""

    @property
    def invoices_read(self) -> int:
        """Those the model reads one by one, which leaves out the rows of ledgers."""
        layouts = len(UNSEEN) * sum(self.unseen) + len(KNOWN) * sum(self.known)
        compared = sum(count for count, _ in self.compared) + self.compared[-1][0]
        others = self.forms + sum(self.public) + 2 * self.twice + 4 * self.single
        return layouts + compared + others + self.long_pdf


FULL = Size()
SMALL = Size(
    unseen=(3, 2, 1),
    known=(0, 0, 0),
    forms=4,
    public=(26, 10, 20),
    compared=((12, 1), (6, 1), (6, 1)),
    twice=3,
    single=3,
    long_pdf=0,
)
"""Some of everything that matters, for a model that may only be asked a few hundred times a day."""


# --- Invoices as they come ---------------------------------------------------

_LIFE: tuple[dict[str, Any], ...] = (
    {},
    {"omit": "invoice_number"},
    {},
    {"fault": "total"},
    {"omit": "tax"},
    {"omit": "invoice_date"},
    {},
    {"fault": "line"},
    {"lines": 45},
    {"omit": "customer_name"},
    {},
    {"fault": "sum"},
    {"omit": "subtotal"},
    {"fault": "tax"},
    {"omit": "total"},
    {},
)
"""Seven of sixteen are in order, one of them without a subtotal and one of several pages. The
others lack something or don't add up."""
_NOT_ON_RECEIPTS = ({"omit": "customer_name"}, {"fault": "line"}, {"lines": 45})


def varied(seed: int, template: str) -> InvoiceSpec:
    """One of the invoices of a series in which everything happens that does in practice."""
    change = _LIFE[seed % len(_LIFE)]
    if template == "receipt" and change in _NOT_ON_RECEIPTS:
        change = {}
    if change.get("omit") == "tax":
        # Nobody asks for a tax that isn't printed: the total is without it as well.
        spec = make_spec(seed, template)
        return replace(spec, tax=None, total=spec.total and spec.total - (spec.tax or 0))
    omit = (change["omit"],) if "omit" in change else ()
    return make_spec(
        seed, template, omit=omit, fault=change.get("fault"), lines=change.get("lines")
    )


def _words(pdf: bytes) -> list[list[str]]:
    with pdfium.PdfDocument(pdf) as document:
        return [page.get_textpage().get_text_bounded().split() for page in document]


def _pdf(specs: Sequence[InvoiceSpec]) -> bytes:
    target = io.BytesIO()
    write_pdf(specs, target)
    return target.getvalue()


def _once(path: Path, write: Callable[[Path], object]) -> Path:
    """Write a file unless it is there from an earlier run."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(f"partial-{path.name}")
        write(partial)
        partial.replace(path)
    return path


def one_pdf(path: Path, specs: Sequence[InvoiceSpec]) -> Case:
    _once(path, lambda target: target.write_bytes(_pdf(specs)))
    return Case(path, [spec.label() for spec in specs])


def one_scan(path: Path, specs: Sequence[InvoiceSpec], level: str, seed: int) -> Case:
    dpi = PHOTO_DPI if level == "poor" else SCAN_DPI

    def write(target: Path) -> None:
        pages = [
            degrade(page, seed + number, level) for number, page in enumerate(render(specs, dpi))
        ]
        write_scan(pages, target, dpi)

    printed = _words(_pdf(specs))
    if len(printed) > 1 and path.suffix in (".jpg", ".png"):
        path = path.with_suffix(".pdf")
    return Case(_once(path, write), [spec.label() for spec in specs], printed)


def _one_by_one(
    folder: Path, name: str, templates: Iterable[str], seeds: Iterator[int], each: int
) -> Iterator[tuple[Path, InvoiceSpec, int]]:
    """So many invoices of each layout. The seeds go on from one layout to the next, so that
    all kinds of flaws occur even where there are only a few of each."""
    for template in templates:
        for seed in itertools.islice(seeds, each):
            yield folder / f"{name}-{template}-{seed}", varied(seed, template), seed


def digital(
    folder: Path, name: str, templates: Iterable[str], seeds: Iterator[int], each: int
) -> list[Case]:
    return [
        replace(one_pdf(path.with_suffix(".pdf"), [spec]), layout=spec.template)
        for path, spec, _ in _one_by_one(folder, name, templates, seeds, each)
    ]


def scanned(
    folder: Path,
    name: str,
    templates: Iterable[str],
    seeds: Iterator[int],
    each: int,
    level: str = "scan",
) -> list[Case]:
    kinds = (".jpg",) if level == "poor" else (".pdf", ".tiff", ".jpg", ".png")
    return [
        replace(
            one_scan(path.with_suffix(kinds[seed % len(kinds)]), [spec], level, seed),
            layout=spec.template,
        )
        for path, spec, seed in _one_by_one(folder, name, templates, seeds, each)
    ]


def _booked(spec: InvoiceSpec) -> Label:
    """What one row of a ledger says about an invoice."""
    label = spec.label() | {"document_type": "ledger_entry"}
    label["subtotal"] = None if spec.net is None else str(spec.net)
    label["expected_issues"] = sorted(spec.expected_issues & {"total_mismatch"})
    del label["line_items"]
    return label


def ledger(path: Path, specs: Sequence[InvoiceSpec]) -> Case:
    _once(path, lambda target: write_ledger(specs, target))
    return Case(path, [_booked(spec) for spec in specs])


def _row(seed: int, template: str) -> InvoiceSpec:
    """Ledgers are mostly in order: one row in ten lacks something or doesn't add up."""
    change: dict[str, Any] = {
        3: {"fault": "total"},
        13: {"omit": ("invoice_number",)},
        23: {"omit": ("invoice_date",)},
        33: {"omit": ("total",)},
    }.get(seed % 40, {})
    return make_spec(seed, template, **change)


def rows(first: int, count: int) -> list[InvoiceSpec]:
    return [_row(seed, PRINTED[seed % len(PRINTED)]) for seed in range(first, first + count)]


def _forms(folder: Path, first: int, count: int) -> list[Case]:
    cases = []
    for seed in range(first, first + count):
        spec = varied(seed, PRINTED[seed % len(PRINTED)])
        path = folder / f"form-{seed}.xlsx"
        _once(path, lambda target, spec=spec: write_form(spec, target))
        cases.append(Case(path, [spec.label()]))
    return cases


def made(folder: Path, first: int, size: Size = FULL) -> dict[str, Group]:
    """Invoices made for this evaluation."""
    seeds, unseen, known = itertools.count(first), len(UNSEEN), len(KNOWN)
    groups = {
        "unseen-digital": Group(
            f"{unseen} layouts kept aside until the measurement, digital PDF",
            digital(folder, "unseen", UNSEEN, seeds, size.unseen[0]),
        ),
        "unseen-scanned": Group(
            f"The same {unseen} layouts, scanned",
            scanned(folder, "unseen-scan", UNSEEN, seeds, size.unseen[1]),
        ),
        "unseen-photos": Group(
            f"The same {unseen} layouts, badly photographed",
            scanned(folder, "unseen-photo", UNSEEN, seeds, size.unseen[2], "poor"),
        ),
        "known-digital": Group(
            f"{known} other layouts, digital PDF",
            digital(folder, "known", KNOWN, seeds, size.known[0]),
        ),
        "known-scanned": Group(
            f"The same {known} layouts, scanned",
            scanned(folder, "known-scan", KNOWN, seeds, size.known[1]),
        ),
        "known-photos": Group(
            f"The same {known} layouts, badly photographed",
            scanned(folder, "known-photo", KNOWN, seeds, size.known[2], "poor"),
        ),
        "forms": Group(
            "Workbooks laid out like an invoice", _forms(folder, first + 900, size.forms)
        ),
        "ledgers": Group(
            "Ledgers with one invoice in each row: XLSX, XLS, CSV",
            [
                ledger(folder / "ledger-a.xlsx", rows(first + 1000, 200)),
                ledger(folder / "ledger-b.xls", rows(first + 1200, 120)),
                ledger(folder / "ledger-c.csv", rows(first + 1400, 200)),
            ],
        ),
    }
    return {name: group for name, group in groups.items() if group.cases}


# --- Public documents --------------------------------------------------------


def spread_over[T](listed: Sequence[T], count: int) -> list[T]:
    """So many of them, taken from the whole list."""
    return [listed[number * len(listed) // count] for number in range(count)]


def _public(source: str, count: int, convert: Callable[[dict], Label]) -> list[Case]:
    folder = public_dataset.CACHE / source / "test"
    listed = folder / "labels.jsonl"
    if not listed.exists() or len(listed.read_text(encoding="utf-8").splitlines()) < count:
        public_dataset.fetch(source, "test", count)
    found = [json.loads(line) for line in listed.read_text(encoding="utf-8").splitlines()]
    return [
        Case(folder / one["file"], [convert(one["label"])]) for one in spread_over(found, count)
    ]


def public(size: Size = FULL) -> dict[str, Group]:
    """Documents and labels that others have published."""
    invoices, layouts, receipts = size.public
    return {
        "public-invoices": Group(
            "Public set of invoice scans (test part)", _public("invoices", invoices, public_invoice)
        ),
        "public-layouts": Group(
            "Public set of made-up invoices: the ten layouts of its test part",
            _public("layouts", layouts, public_layout),
            complete=False,
        ),
        "public-receipts": Group(
            "Public set of photographed till receipts (test part)",
            _public("receipts", receipts, public_receipt),
            complete=False,
        ),
    }


# --- A lot at once -----------------------------------------------------------


def mixed(first: int, count: int) -> list[InvoiceSpec]:
    """Invoices of all layouts, as they are when a day's mail becomes one file."""
    return [varied(seed, PRINTED[seed % len(PRINTED)]) for seed in range(first, first + count)]


# --- Files that are broken, or not what they seem ----------------------------


@dataclass(frozen=True)
class Odd:
    what: str
    path: Path
    ends: str
    """``rejected`` when it is uploaded, ``failed`` when it is read, or ``needs_review``."""
    codes: tuple[str, ...]
    """What the reason should be called. Any one of these is right."""


def _huge_picture() -> bytes:
    """A few kilobytes that unpack to 900 million pixels."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        checksum = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + checksum

    side = 30_000
    row = b"\0" + bytes(side // 8)
    packer = zlib.compressobj(9)
    pixels = b"".join(packer.compress(row) for _ in range(side)) + packer.flush()
    header = struct.pack(">IIBBBBB", side, side, 1, 0, 0, 0, 0)
    signature = b"\x89PNG\r\n\x1a\n"
    return signature + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def _unpacks_to_a_gigabyte() -> bytes:
    target = io.BytesIO()
    with (
        zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive,
        archive.open("xl/worksheets/sheet1.xml", "w", force_zip64=True) as sheet,
    ):
        for _ in range(1024):
            sheet.write(bytes(1024 * 1024))
    return target.getvalue()


def _plain_pdf(lines: Sequence[str], password: str | None = None) -> bytes:
    target = io.BytesIO()
    canvas = Canvas(target, pagesize=A4, encrypt=password)
    for index, line in enumerate(lines):
        canvas.drawString(60, 780 - 18 * index, line)
    canvas.showPage()
    canvas.save()
    return target.getvalue()


def _without_page(pdf: bytes, number: int) -> bytes:
    """Point one entry of the list of pages at an object that doesn't exist."""
    start = pdf.index(b"[", pdf.index(b"/Kids")) + 1
    end = pdf.index(b"]", start)
    entries = pdf[start:end].split(b"R")
    digits = entries[number - 1].split()[0]
    entries[number - 1] = entries[number - 1].replace(digits, b"99999", 1)
    return pdf[:start] + b"R".join(entries) + pdf[end:]


def odd(folder: Path, first: int) -> list[Odd]:
    """Everything that should not stop the system, or be mistaken for an invoice."""
    good = _pdf([make_spec(first, "classic")])
    batch = _pdf([make_spec(first + number, "classic") for number in range(1, 5)])
    picture = io.BytesIO()
    render([make_spec(first + 5, "strip")], 100)[0].save(picture, "JPEG")
    book = folder / "odd" / "whole.xlsx"
    _once(book, lambda target: write_ledger(rows(first + 10, 30), target))
    workbook = book.read_bytes()

    def file(name: str, data: bytes) -> Path:
        return _once(folder / "odd" / name, lambda target: target.write_bytes(data))

    refused, failed, asked = "rejected", "failed", "needs_review"
    return [
        Odd("An empty file", file("empty.pdf", b""), refused, ("empty_file",)),
        Odd("A Word document", file("letter.docx", workbook), refused, ("unsupported_type",)),
        Odd(
            "A program named .pdf", file("tool.pdf", b"MZ\x90\0" * 99), refused, ("type_mismatch",)
        ),
        Odd(
            "A picture named .xlsx", file("a.xlsx", picture.getvalue()), refused, ("type_mismatch",)
        ),
        Odd(
            "A PDF of which a third arrived",
            file("cut.pdf", good[: len(good) // 3]),
            failed,
            ("corrupt_file",),
        ),
        Odd(
            "A PDF with a password",
            file("locked.pdf", _plain_pdf(["Invoice"], "secret")),
            failed,
            ("password_protected",),
        ),
        Odd(
            "A photo that was cut off",
            file("cut.jpg", picture.getvalue()[:9000]),
            failed,
            ("unreadable",),
        ),
        Odd(
            "A few bytes with the signature of a PNG",
            file("cut.png", b"\x89PNG\r\n\x1a\n" + b"\7" * 500),
            failed,
            ("corrupt_file",),
        ),
        Odd(
            "A picture of 900 million pixels in 110 KB",
            file("huge.png", _huge_picture()),
            failed,
            ("image_too_large",),
        ),
        Odd(
            "A workbook that was cut off",
            file("cut.xlsx", workbook[: len(workbook) // 2]),
            failed,
            ("corrupt_file",),
        ),
        Odd(
            "A workbook that unpacks to a gigabyte",
            file("bomb.xlsx", _unpacks_to_a_gigabyte()),
            failed,
            ("expands_too_much",),
        ),
        Odd(
            "A PDF with one damaged page of four",
            file("page-lost.pdf", _without_page(batch, 3)),
            asked,
            ("unreadable_pages",),
        ),
        Odd(
            "A PDF with an empty page",
            file("blank.pdf", _plain_pdf([])),
            asked,
            ("no_invoice_found",),
        ),
        Odd(
            "A letter that is not an invoice",
            file(
                "letter.pdf",
                _plain_pdf(
                    [
                        "Dear Ms Baker,",
                        "thank you for the pleasant conversation on Tuesday.",
                        "We look forward to your visit in spring.",
                        "Kind regards",
                    ]
                ),
            ),
            asked,
            ("no_invoice_found",),
        ),
        Odd(
            "A table without invoices",
            file("staff.csv", b"Name,Room\nBaker,12\nCole,14\n"),
            asked,
            ("no_invoice_found",),
        ),
    ]
