"""Reading PDFs with PDFium: page counts, the text layer and page images."""

from __future__ import annotations

import ctypes
import math
import threading
from collections.abc import Generator, Iterable, Sequence
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as raw

from docintel.pipeline import pictures
from docintel.pipeline.errors import DocumentError
from docintel.pipeline.layout import Box, Page, PageSource, Word, around
from docintel.pipeline.visible import Drawing, Piece, address_of

_LOCK = threading.RLock()
"""PDFium is not thread-safe. Workers use processes, but the API serves pages from threads."""

MIN_CHARACTERS = 12
MAX_CHARACTERS = 200_000
"""On one page. A page of small print has 10,000, and more than this only serves to keep the
program busy."""
MAX_UNREADABLE = 0.15
SMALLEST = 2.5
"""Letters that are less high than this, in points, can't be read. Small print has 6 to 8."""
SCAN_COVERAGE = 0.5
SCAN_CAPTION_CHARACTERS = 120
MAX_SKEW = 5
"""Text that is off by more degrees than this was turned on purpose."""
OTHER_TEXT = 2.5
"""Letters that are this many times as high as the ones before are not of the same word.
Small raised cents or ordinals are about half as high as what they belong to."""
_LINE_END_HYPHENS = (0x02, 0xFFFE)
_UNREADABLE = "\ufffd"


@contextmanager
def open_pdf(path: Path) -> Generator[pdfium.PdfDocument]:
    """Open a PDF, turning PDFium's errors into ones a person can act on."""
    with _LOCK:
        try:
            document = pdfium.PdfDocument(path)
        except pdfium.PdfiumError as error:
            if getattr(error, "err_code", None) in (raw.FPDF_ERR_PASSWORD, raw.FPDF_ERR_SECURITY):
                raise DocumentError(
                    "password_protected",
                    "The PDF is password-protected. Upload a copy without a password.",
                ) from error
            raise DocumentError(
                "corrupt_file", "The PDF is damaged and can't be opened."
            ) from error
        try:
            yield document
        finally:
            document.close()


def _load(document: pdfium.PdfDocument, number: int) -> pdfium.PdfPage:
    try:
        return document[number - 1]
    except pdfium.PdfiumError as error:
        raise DocumentError("corrupt_page", f"Page {number} is damaged.") from error


def render(
    document: pdfium.PdfDocument, number: int, dpi: int = 200, max_side: int | None = None
) -> np.ndarray:
    """Draw one page (counted from 1) as a BGR image."""
    page = _load(document, number)
    try:
        scale = dpi / 72
        if max_side:
            scale = min(scale, max_side / max(page.get_size()))
        bitmap = page.render(scale=scale)
        return bitmap.to_numpy()[:, :, :3].copy()
    except pdfium.PdfiumError as error:
        raise DocumentError("corrupt_page", f"Page {number} is damaged.") from error
    finally:
        page.close()


def read_text_layer(document: pdfium.PdfDocument, number: int) -> Page | None:
    """Words from the PDF's own text, or ``None`` when the page needs OCR.

    OCR is needed when there is no text, only pictures or outlines, when the fonts carry no
    usable character mapping, or when the page is a scan: then the text is only a caption
    stamped over it, or what the scanner recognised. That can't be seen on the page, and
    nobody knows how sure the scanner was of it. It also turns a page upright on which most of
    the text runs up, down or upside down.
    """
    page = _load_as_shown(document, number)
    try:
        width, height = page.get_size()
        pieces = _pieces(page, width, height)
        drawing = Drawing(page, pieces)
        if drawing.is_overwritten:
            return None
        drawing.look()
        seen, hidden = _count(pieces, visible=True), _count(pieces, visible=False)
        covered = _covered_by_pictures(page)
        if covered >= SCAN_COVERAGE and (seen < SCAN_CAPTION_CHARACTERS or hidden > seen):
            return None
        drawing.look(closely=True)
        shown = [piece for piece in pieces if piece.visible]
        letters = [letter for piece in shown for letter in piece.letters]
        if len(letters) < MIN_CHARACTERS and drawing.has_more_than_text:
            return None
        turned = sum(len(piece.letters) for piece in shown if piece.turned)
        unreadable = sum(
            letter == _UNREADABLE or "\ue000" <= letter <= "\uf8ff" for letter in letters
        )
        if letters and (unreadable / len(letters) > MAX_UNREADABLE or 2 * turned > len(letters)):
            return None
        return Page(number, width, height, PageSource.TEXT, _words(pieces))
    except pdfium.PdfiumError as error:
        raise DocumentError("corrupt_page", f"Page {number} is damaged.") from error
    finally:
        page.close()


def read_pictures(
    document: pdfium.PdfDocument, number: int, dpi: int = 200, max_side: int = 2400
) -> list[tuple[Box, np.ndarray]]:
    """The pictures that can be seen on a page, without the page's own text, and their places."""
    page = _load_as_shown(document, number)
    try:
        places = pictures.find(page)
        return [(place, pictures.draw(page, place, dpi, max_side)) for place in places]
    except pdfium.PdfiumError as error:
        raise DocumentError("corrupt_page", f"Page {number} is damaged.") from error
    finally:
        page.close()


def _load_as_shown(document: pdfium.PdfDocument, number: int) -> pdfium.PdfPage:
    """A page whose text has all that was typed into a form or written on it later."""
    page = _load(document, number)
    if (
        raw.FPDFPage_GetAnnotCount(page) > 0
        and raw.FPDFPage_Flatten(page, raw.FLAT_NORMALDISPLAY) == raw.FLATTEN_SUCCESS
    ):
        page.close()
        page = _load(document, number)
    return page


def _count(pieces: Iterable[Piece], *, visible: bool) -> int:
    return sum(len(piece.letters) for piece in pieces if piece.visible == visible)


def _share(image: pdfium.PdfObject, page: pdfium.PdfPage) -> float:
    left, bottom, right, top = page.get_cropbox()
    x0, y0, x1, y1 = image.get_bounds()
    width = max(0.0, min(x1, right) - max(x0, left))
    height = max(0.0, min(y1, top) - max(y0, bottom))
    return width * height / max((right - left) * (top - bottom), 1.0)


def _covered_by_pictures(page: pdfium.PdfPage) -> float:
    images = page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=3)
    return sum(_share(image, page) for image in images)


def _words(pieces: Iterable[Piece]) -> list[Word]:
    """The words that can be seen. One that has a hidden part falls into two."""
    words: list[list[Piece]] = []
    goes_on = False
    for piece in pieces:
        if not piece.visible:
            goes_on = False
        elif goes_on and not piece.begins:
            words[-1].append(piece)
        else:
            words.append([piece])
            goes_on = True
    return [
        Word(
            "".join(letter for part in parts for letter in part.letters),
            *(around([part.place for part in parts]) if len(parts) > 1 else parts[0].place),
            slanted=parts[0].slanted,
        )
        for parts in words
    ]


def _pieces(page: pdfium.PdfPage, width: float, height: float) -> list[Piece]:
    """All text of a page, in the order of the lines and also what can't be seen."""
    text_page = page.get_textpage()
    if text_page.count_chars() > MAX_CHARACTERS:
        text_page.close()
        raise DocumentError("too_much_text", "The page has more text than fits on paper.")
    left, bottom, _, _ = page.get_cropbox()
    rotation = page.get_rotation()
    # On a page that was made smaller as a whole, the letters are smaller too.
    smallest = min(SMALLEST, SMALLEST * max(width, height) / 842)
    rect = raw.FS_RECTF()
    pointer = ctypes.byref(rect)

    pieces: list[Piece] = []
    box = [0.0, 0.0, 0.0, 0.0]
    begins = True
    height_of_last = 0.0

    def place_the_last() -> None:
        if pieces:
            x0, y0, x1, y1 = _displayed(box, rotation, width, height)
            pieces[-1].place = (x0 / width, y0 / height, x1 / width, y1 / height)

    try:
        for index in range(text_page.count_chars()):
            code = raw.FPDFText_GetUnicode(text_page, index)
            if code in _LINE_END_HYPHENS:
                code = 0x2D
            letter = chr(code) if code else _UNREADABLE
            if letter.isspace():
                begins = True
                continue
            if not letter.isprintable():
                letter = _UNREADABLE  # also half a surrogate pair, which can't be stored
            if not raw.FPDFText_GetLooseCharBox(text_page, index, pointer):
                continue
            x0, y0 = rect.left - left, rect.bottom - bottom
            x1, y1 = rect.right - left, rect.top - bottom
            begins |= _runs_into(text_page, index, y1 - y0, height_of_last)
            height_of_last = y1 - y0
            text = raw.FPDFText_GetTextObject(text_page, index)
            drawn_by = address_of(text)
            if begins or drawn_by != pieces[-1].drawn_by:
                place_the_last()
                box[:] = x0, y0, x1, y1
                angle = _angle(text_page, index, rotation)
                slanted = MAX_SKEW < angle < 360 - MAX_SKEW
                mode = raw.FPDFTextObj_GetTextRenderMode(text)
                pieces.append(
                    Piece(
                        drawn_by,
                        begins=begins,
                        slanted=slanted,
                        turned=slanted and min(angle % 90, -angle % 90) <= MAX_SKEW,
                        hidden=mode == raw.FPDF_TEXTRENDERMODE_INVISIBLE
                        or max(x1 - x0, y1 - y0) < smallest,
                    )
                )
                begins = False
            else:
                box[:] = min(box[0], x0), min(box[1], y0), max(box[2], x1), max(box[3], y1)
            pieces[-1].letters.append(letter)
        place_the_last()
    finally:
        text_page.close()
    return pieces


def _angle(text_page: pdfium.PdfTextPage, index: int, rotation: int) -> float:
    """How far a letter is turned clockwise on the page as it is shown, in degrees."""
    return (math.degrees(raw.FPDFText_GetCharAngle(text_page, index)) + rotation) % 360


def _runs_into(text_page: pdfium.PdfTextPage, index: int, height: float, before: float) -> bool:
    """Whether another text starts at this letter without a space, as behind a watermark.

    The letters of a slanted word differ in height as well, but not in their angle.
    """
    if max(height, before) <= OTHER_TEXT * min(height, before):
        return False
    angle = raw.FPDFText_GetCharAngle(text_page, index)
    return angle == 0 or angle != raw.FPDFText_GetCharAngle(text_page, index - 1)


def _displayed(box: Sequence[float], rotation: int, width: float, height: float) -> Box:
    """Convert a box from PDF space (origin bottom left, unrotated) to the page as shown."""
    x0, y0, x1, y1 = box
    match rotation:
        case 90:
            return y0, x0, y1, x1
        case 180:
            return width - x1, y0, width - x0, y1
        case 270:
            return width - y1, height - x1, width - y0, height - x0
        case _:
            return x0, height - y1, x1, height - y0
