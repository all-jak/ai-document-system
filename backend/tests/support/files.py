"""Small real files to feed the pipeline."""

from __future__ import annotations

import io
from collections.abc import Sequence
from pathlib import Path

import openpyxl
from evaluation.invoices import InvoiceSpec
from evaluation.synthetic import make_spec, write_ledger, write_pdf
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from tests.support.papers import Paper, know, paper_of


def invoice_pdf(*seeds: int, template: str = "classic", **options) -> bytes:
    return specs_pdf([make_spec(seed, template, **options) for seed in seeds])


def specs_pdf(specs: Sequence[InvoiceSpec]) -> bytes:
    know(*map(paper_of, specs))
    target = io.BytesIO()
    write_pdf(specs, target)
    return target.getvalue()


def ledger(folder: Path, *seeds: int, name: str = "ledger.xlsx") -> Path:
    write_ledger([make_spec(seed, "classic") for seed in seeds], folder / name)
    return folder / name


def text_pdf(
    *pages: Sequence[str], papers: Sequence[Paper] = (), encrypt: str | None = None
) -> bytes:
    """A PDF with plain lines of text. ``papers`` are the invoices that they make up."""
    know(*papers)
    target = io.BytesIO()
    canvas = Canvas(target, pagesize=A4, encrypt=encrypt)
    for lines in pages:
        for index, line in enumerate(lines):
            canvas.drawString(60, 780 - 18 * index, line)
        canvas.showPage()
    canvas.save()
    return target.getvalue()


def with_damaged_page(pdf: bytes, number: int) -> bytes:
    """Point one entry of the page tree at an object that does not exist."""
    start = pdf.index(b"[", pdf.index(b"/Kids")) + 1
    end = pdf.index(b"]", start)
    references = pdf[start:end].split(b"R")
    digits = references[number - 1].split()[0]
    references[number - 1] = references[number - 1].replace(digits, b"999", 1)
    return pdf[:start] + b"R".join(references) + pdf[end:]


def workbook(sheets: dict[str, list[list[object]]], papers: Sequence[Paper] = ()) -> bytes:
    """``papers`` are the invoices that have a sheet of their own, laid out like printed ones."""
    know(*papers)
    book = openpyxl.Workbook()
    book.remove(book.active)
    for title, rows in sheets.items():
        sheet = book.create_sheet(title)
        for row in rows:
            sheet.append(row)
    target = io.BytesIO()
    book.save(target)
    return target.getvalue()
