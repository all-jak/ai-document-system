"""One way to read any supported file, page by page.

Workers read a long PDF in batches, so a source is opened once per batch and a
page that can't be read raises without affecting the pages around it.
"""

from __future__ import annotations

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np
import pypdfium2 as pdfium

from docintel.pipeline import pdf, pictures
from docintel.pipeline.files import FileKind, check_archive
from docintel.pipeline.image import WORKING_SIDE, count_frames, load_frame
from docintel.pipeline.layout import Page
from docintel.pipeline.spreadsheet import Sheet, read_csv, read_workbook, sheet_pages

OCR_DPI = 200
OCR_MAX_SIDE = 2400


class Source(Protocol):
    page_count: int
    sheets: Mapping[int, Sheet]
    """Those of a workbook, each under the page that it starts on."""

    def read(self, number: int) -> Page: ...

    def image(self, number: int, max_side: int | None = None) -> np.ndarray: ...


@contextmanager
def open_source(path: Path, kind: FileKind, ocr_threads: int = 2) -> Generator[Source]:
    match kind:
        case FileKind.PDF:
            with pdf.open_pdf(path) as document:
                yield PdfSource(document, ocr_threads)
        case FileKind.IMAGE:
            yield ImageSource(path, ocr_threads)
        case FileKind.SPREADSHEET:
            if path.read_bytes()[:2] == b"PK":
                check_archive(path)
            yield SheetSource(read_workbook(path))
        case FileKind.CSV:
            yield SheetSource([read_csv(path)])


def _read_image(image: np.ndarray, number: int, threads: int) -> Page:
    # The OCR models take a second and 200 MB to load; text PDFs never need them.
    from docintel.pipeline.ocr import read_image

    return read_image(image, number, threads)


class _Pages:
    page_count: int
    sheets: Mapping[int, Sheet]

    def _check(self, number: int) -> None:
        if not 1 <= number <= self.page_count:
            raise IndexError(f"page {number} of {self.page_count}")


class PdfSource(_Pages):
    def __init__(self, document: pdfium.PdfDocument, ocr_threads: int) -> None:
        self._document = document
        self._threads = ocr_threads
        self._letterheads: dict[bytes, Page] = {}
        """What was read on pictures so far. Many are on every page."""
        self.page_count = len(document)
        self.sheets = {}

    def read(self, number: int) -> Page:
        self._check(number)
        page = pdf.read_text_layer(self._document, number)
        if page is None:
            image = pdf.render(self._document, number, OCR_DPI, OCR_MAX_SIDE)
            return _read_image(image, number, self._threads)
        found = pdf.read_pictures(self._document, number, OCR_DPI, OCR_MAX_SIDE)
        return pictures.add(page, [(place, self._read_picture(image)) for place, image in found])

    def _read_picture(self, image: np.ndarray) -> Page:
        key = sha256(repr(image.shape).encode() + image.tobytes()).digest()
        if key not in self._letterheads:
            self._letterheads[key] = _read_image(image, 1, self._threads)
        return self._letterheads[key]

    def image(self, number: int, max_side: int | None = None) -> np.ndarray:
        self._check(number)
        dpi = 300 if max_side else OCR_DPI
        return pdf.render(self._document, number, dpi, max_side or OCR_MAX_SIDE)


class ImageSource(_Pages):
    def __init__(self, path: Path, ocr_threads: int) -> None:
        self._path = path
        self._threads = ocr_threads
        self.page_count = count_frames(path)
        self.sheets = {}

    def read(self, number: int) -> Page:
        return _read_image(self.image(number), number, self._threads)

    def image(self, number: int, max_side: int | None = None) -> np.ndarray:
        self._check(number)
        frame = load_frame(self._path, number, max_side or WORKING_SIDE)
        if max_side and max(frame.shape) > max_side:
            scale = max_side / max(frame.shape)
            frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        return frame


class SheetSource(_Pages):
    def __init__(self, sheets: list[Sheet]) -> None:
        self._pages: list[Page] = []
        self.sheets = {}
        for sheet in sheets:
            first_page = len(self._pages) + 1
            self.sheets[first_page] = sheet
            self._pages += sheet_pages(sheet, first_page)
        self.page_count = len(self._pages)

    def read(self, number: int) -> Page:
        self._check(number)
        return self._pages[number - 1]

    def image(self, number: int, max_side: int | None = None) -> np.ndarray:
        raise LookupError("spreadsheets have no page image")
