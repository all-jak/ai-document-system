"""Telling which of a PDF's text can be seen.

A PDF can hold text that nobody sees: white on white, behind a picture, beside the page, or in
letters that are marked as invisible. Whoever pays an invoice goes by what is printed, so hidden
text must not be read either. There are too many ways to hide it to look for each of them.
Instead, the page is drawn with and without its text. What makes no difference can't be seen.
"""

from __future__ import annotations

import ctypes
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from math import ceil, sqrt

import cv2
import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as raw

from docintel.pipeline.layout import Box

CONTRAST = 24
"""Of the 255 steps between black and white. A grey that differs less from its paper is hard to
notice, and harder to read."""
_MOST_PIXELS = 4_000_000
"""Eight times a usual page at 72 dpi, at which most texts can be told from none."""
_CLOSER = 3
_MOST_LAYERS = 8

type _Pixels = tuple[slice, slice]


@dataclass(slots=True)
class Piece:
    """Letters of a word that were drawn in one go."""

    drawn_by: int
    """The address of the text object."""
    begins: bool
    """Whether a word begins with it."""
    slanted: bool
    turned: bool
    """By a right angle or two."""
    hidden: bool
    """Whether it can't be seen for certain."""
    letters: list[str] = field(default_factory=list)
    place: Box = (0.0, 0.0, 0.0, 0.0)
    """In shares of the page as it is shown, from the top left."""
    visible: bool = False


class Drawing:
    """A page that can be drawn without its text, and with some of it."""

    def __init__(self, page: pdfium.PdfPage, pieces: Iterable[Piece]) -> None:
        self._page = page
        self._texts = {
            address_of(text.raw): text.raw
            for text in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT])
        }
        width, height = page.get_size()
        self._scale = min(1.0, sqrt(_MOST_PIXELS / (width * height)))
        pieces = list(pieces)
        # A text that is printed twice to look bold is read only once. The other one belongs to
        # no piece, and has to be there whenever its twin is looked for.
        self._twins = self._texts.keys() - {piece.drawn_by for piece in pieces}
        self._bare = self._draw(set(), self._scale, in_color=False)
        self._layers = _layers([one for one in pieces if not one.hidden], self._bare.shape)

    @property
    def has_more_than_text(self) -> bool:
        return int(self._bare.max()) - int(self._bare.min()) >= CONTRAST

    @property
    def is_overwritten(self) -> bool:
        """Whether so many texts stand on top of each other that only a picture can show them."""
        return self._layers is None

    def look(self, *, closely: bool = False) -> None:
        """Mark the pieces that can be seen. What is small, pale, or as bright as its background
        takes a closer look. That costs far more, so it is only taken at what is left."""
        left = [layer for layer in self._layers or () if not all(piece.visible for piece in layer)]
        if not left:
            return
        scale = self._scale * (_CLOSER if closely else 1)
        bare = self._draw(set(), scale, in_color=True) if closely else self._bare
        for layer in left:
            texts = {piece.drawn_by for piece in layer} | self._twins
            change = cv2.absdiff(self._draw(texts, scale, in_color=closely), bare)
            for piece in layer:
                part = change[_pixels(piece, change.shape)]
                piece.visible |= part.size > 0 and int(part.max()) >= CONTRAST

    def _draw(self, texts: Collection[int], scale: float, *, in_color: bool) -> np.ndarray:
        for address, text in self._texts.items():
            raw.FPDFPageObj_SetIsActive(text, address in texts)
        return self._page.render(scale=scale, grayscale=not in_color).to_numpy().copy()


def address_of(handle: ctypes._Pointer) -> int:
    """What tells one object of a page from the others."""
    return ctypes.addressof(handle.contents) if handle else 0


def _layers(pieces: Sequence[Piece], shape: Sequence[int]) -> list[list[Piece]] | None:
    """The pieces in groups that can be drawn together because none of a group touch each other.

    Otherwise a hidden text would seem to be visible because of another one at the same place,
    such as an amount that was covered before the new one was written over it.
    """
    texts: defaultdict[int, list[Piece]] = defaultdict(list)
    for piece in pieces:
        texts[piece.drawn_by].append(piece)
    layers: list[list[Piece]] = []
    taken: list[np.ndarray] = []
    for text in texts.values():
        around = [_pixels(piece, shape, margin=1) for piece in text]
        free = (
            number
            for number, places in enumerate(taken)
            if not any(places[place].any() for place in around)
        )
        number = next(free, len(layers))
        if number == _MOST_LAYERS:
            return None
        if number == len(layers):
            layers.append([])
            taken.append(np.zeros(shape[:2], dtype=bool))
        layers[number] += text
        for piece in text:
            taken[number][_pixels(piece, shape)] = True
    return layers


def _pixels(piece: Piece, shape: Sequence[int], margin: int = 0) -> _Pixels:
    x0, y0, x1, y1 = piece.place
    top, bottom = int(y0 * shape[0]) - margin, ceil(y1 * shape[0]) + margin
    left, right = int(x0 * shape[1]) - margin, ceil(x1 * shape[1]) + margin
    return slice(max(top, 0), max(bottom, 0)), slice(max(left, 0), max(right, 0))
