"""Pictures on a page that has text of its own: a logo, a letterhead, or an invoice that was
scanned and pasted into a letter. What is printed on them is found by OCR and joins the text.
"""

from __future__ import annotations

import ctypes
from collections.abc import Collection, Iterator, Sequence
from dataclasses import replace
from heapq import merge
from math import sqrt
from statistics import fmean

import cv2
import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as raw

from docintel.pipeline.layout import LARGE, Box, Page, PageSource, Word, around
from docintel.pipeline.visible import CONTRAST, MOST_PIXELS

NARROWEST, LOWEST = 24, 4
"""What can be seen of a picture is larger than this, in points, if there is text on it. Smaller
ones are symbols and lines."""
APART = 8
"""Pictures that are closer to each other than this, in points, are parts of one."""
MARGIN = 10
"""Points around what can be seen of a picture. OCR misses text that has no space around it."""
MOST = 10
"""More pictures than this are taken for one."""
MOSTLY = 0.3
"""A page with a larger share of its letters on pictures is as good as a scan."""
HIDES = 0.3
"""Text that lies over so much of a word replaces it."""


def find(page: pdfium.PdfPage) -> list[Box]:
    """Where the page has pictures that may hold text, in shares of it from the top left.

    The page is drawn with and without a picture, which shows what can be seen of it, and where.
    """
    images = [one.raw for one in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE])]
    if not images:
        return []
    width, height = page.get_size()
    scale = min(1.0, sqrt(MOST_PIXELS / (width * height)))
    complete = _drawn(page, scale)

    def seen_of(hidden: Collection[ctypes._Pointer]) -> Iterator[Box]:
        _show(hidden, False)
        change = cv2.absdiff(complete, _drawn(page, scale)) >= CONTRAST
        _show(hidden, True)
        x, y, across, down = cv2.boundingRect(change.astype(np.uint8))
        if across:
            yield x / scale, y / scale, (x + across) / scale, (y + down) / scale

    everything = list(seen_of(images))
    boxes = everything
    if everything and 1 < len(images) <= MOST:
        boxes = [box for image in images for box in seen_of([image])]
        # Without one of two that are the same at the same place, nothing changes.
        is_all = bool(boxes) and around(boxes) == around([*boxes, *everything])
        boxes = _joined(boxes) if is_all else everything
    return [
        (
            max(x0 - MARGIN, 0.0) / width,
            max(y0 - MARGIN, 0.0) / height,
            min(x1 + MARGIN, width) / width,
            min(y1 + MARGIN, height) / height,
        )
        for x0, y0, x1, y1 in boxes
        if x1 - x0 >= NARROWEST and y1 - y0 >= LOWEST
    ]


def draw(page: pdfium.PdfPage, place: Box, dpi: int, max_side: int) -> np.ndarray:
    """A part of the page without the page's own text, as a BGR image."""
    _show([one.raw for one in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT])], False)
    width, height = page.get_size()
    x0, y0, x1, y1 = place
    side = max((x1 - x0) * width, (y1 - y0) * height)
    bitmap = page.render(
        scale=min(dpi / 72, max_side / side),
        crop=(x0 * width, (1 - y1) * height, (1 - x1) * width, y0 * height),
    )
    return bitmap.to_numpy()[:, :, :3].copy()


def _show(objects: Collection[ctypes._Pointer], shown: bool) -> None:
    for one in objects:
        raw.FPDFPageObj_SetIsActive(one, shown)


def _drawn(page: pdfium.PdfPage, scale: float) -> np.ndarray:
    return page.render(scale=scale, grayscale=True).to_numpy().copy()


def _joined(boxes: Sequence[Box]) -> list[Box]:
    """The boxes, of which those that are close to each other have become one."""
    apart: list[Box] = []
    for box in boxes:
        near = [other for other in apart if _is_near(box, other)]
        apart = [other for other in apart if other not in near] + [around([box, *near])]
    return apart if len(apart) == len(boxes) else _joined(apart)


def _is_near(one: Box, other: Box) -> bool:
    return (
        max(one[0], other[0]) - min(one[2], other[2]) <= APART
        and max(one[1], other[1]) - min(one[3], other[3]) <= APART
    )


def add(page: Page, pictures: Sequence[tuple[Box, Page]]) -> Page:
    """The page with what was read on its pictures, each line between those above and below it."""
    lines = [
        words
        for place, read in pictures
        for line in read.lines()
        if (words := _not_hidden([_on_page(word, read, place) for word in line], page.words))
    ]
    if not lines:
        return page
    every = merge(page.lines(), sorted(lines, key=_middle), key=_middle)
    joined = [replace(word, line=number) for number, line in enumerate(every) for word in line]
    own, added = _letters(page.words), sum(map(_letters, lines))
    if added <= MOSTLY * (own + added):
        return replace(page, words=joined)
    main = max((read for _, read in pictures), key=lambda read: _letters(read.words))
    return replace(
        page,
        words=joined,
        source=PageSource.OCR,
        ocr_confidence=main.ocr_confidence,
        warnings=main.warnings,
        digit=main.digit,
    )


def _on_page(word: Word, read: Page, place: Box) -> Word:
    """A word of a picture where it can be seen on the page.

    One that was pasted in sideways is read upright. Its words then keep the order they have on
    it, which their real places would not show.
    """
    across = down = 0.0
    if read.skew and not read.turn:
        centre = read.width / 2, read.height / 2
        x, y = (word.x0 + word.x1) / 2 * read.width, word.middle * read.height
        moved = cv2.getRotationMatrix2D(centre, -read.skew, 1.0) @ (x, y, 1)
        across, down = (moved[0] - x) / read.width, (moved[1] - y) / read.height
    left, top, right, bottom = place
    return replace(
        word,
        x0=left + (word.x0 + across) * (right - left),
        y0=top + (word.y0 + down) * (bottom - top),
        x1=left + (word.x1 + across) * (right - left),
        y1=top + (word.y1 + down) * (bottom - top),
    )


def _not_hidden(words: Sequence[Word], printed: Sequence[Word]) -> list[Word]:
    """Those that no text of the page was printed over, unless in much larger letters."""

    def is_over(other: Word, word: Word) -> bool:
        across = min(other.x1, word.x1) - max(other.x0, word.x0)
        down = min(other.y1, word.y1) - max(other.y0, word.y0)
        return (
            across > HIDES * (word.x1 - word.x0)
            and down > HIDES * (word.y1 - word.y0)
            and other.y1 - other.y0 < LARGE * (word.y1 - word.y0)
        )

    top, bottom = min(word.y0 for word in words), max(word.y1 for word in words)
    near = [other for other in printed if other.y0 < bottom and other.y1 > top]
    return [word for word in words if not any(is_over(other, word) for other in near)]


def _middle(line: Sequence[Word]) -> float:
    return fmean(word.middle for word in line)


def _letters(words: Sequence[Word]) -> int:
    return sum(len(word.text) for word in words)
