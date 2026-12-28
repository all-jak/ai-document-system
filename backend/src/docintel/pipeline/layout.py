"""Words with positions, and the lines and columns they form.

Every reader (PDF text, OCR, spreadsheets) produces the same :class:`Page`, so
nothing downstream needs to know where the words came from. Positions are
fractions of the page size measured from the top left, which makes them
independent of the resolution a page was read or is displayed at.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cached_property
from itertools import pairwise
from operator import itemgetter
from statistics import fmean, median_low
from typing import Any, Self

from docintel.domain.amounts import is_signed_currency
from docintel.pipeline.scanned import COLUMN_GAP

SEGMENT_GAP = 0.9
"""Words further apart than this many line heights belong to different columns."""
LARGE = 1.8
"""Words this many times as high as the others can stand beside several lines of them."""

_BESIDE_AMOUNTS = re.compile(r"^(?:\W+|[A-Z]{3})$")
"""Signs and currency codes."""
_ABBREVIATION = re.compile(r"^(?:#|n[°ºro]\.?|num\.?)$", re.IGNORECASE)
_IDENTIFIER = re.compile(r"^#?[A-Z]{0,6}[-/]?\d[\w/-]{2,}$", re.IGNORECASE)
"""No amount, which would have a decimal mark or a sign."""

type Box = tuple[float, float, float, float]
type Place = tuple[int, int, int]
"""Where a text stands: the number of the page, the row on it and the segment of that row."""


class PageSource(StrEnum):
    TEXT = "text"
    OCR = "ocr"
    SHEET = "sheet"


@dataclass(frozen=True, slots=True)
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    confidence: float = 1.0
    cell: str | None = None
    line: int | None = None
    """The line on the paper, for pages read from an image that may be warped."""
    slanted: bool = False
    """Printed at an angle, as many stamps and watermarks are, and what runs up the margin."""

    @property
    def middle(self) -> float:
        return (self.y0 + self.y1) / 2


def cover(words: Sequence[Word]) -> Box:
    """The smallest box around all the words."""
    return (
        round(min(word.x0 for word in words), 5),
        round(min(word.y0 for word in words), 5),
        round(max(word.x1 for word in words), 5),
        round(max(word.y1 for word in words), 5),
    )


def around(places: Sequence[Box]) -> Box:
    """The smallest box around all the others."""
    lefts, tops, rights, bottoms = zip(*places, strict=True)
    return min(lefts), min(tops), max(rights), max(bottoms)


def text_of(words: Iterable[Word]) -> str:
    return " ".join(word.text for word in words)


def _in_lines(words: Sequence[Word], aspect: float) -> list[list[Word]]:
    """Words on the same height, from top to bottom, and last what is printed across them.

    ``aspect`` is the height of the page divided by its width. Large text that stands on a line of
    its own is listed where it begins, not at its middle: a smaller heading beside it, which
    begins a little lower, would otherwise come first and seem to be the heading of that text.
    """
    slanted = _by_distance([word for word in words if word.slanted], aspect)
    lines, large, across = _sort_out([word for word in words if not word.slanted], aspect)
    placed = [(_middle(line), line) for line in lines] + [(_top(line), line) for line in large]
    return [*(line for _, line in sorted(placed, key=itemgetter(0))), *across, *slanted]


def _by_distance(words: Sequence[Word], aspect: float) -> list[list[Word]]:
    """Texts at any angle, made of the words that follow each other closely."""

    def thickness(word: Word) -> float:
        return min(word.x1 - word.x0, (word.y1 - word.y0) * aspect)

    texts: list[list[Word]] = []
    for word in words:
        last = texts[-1][-1] if texts else word
        across = max(word.x0 - last.x1, last.x0 - word.x1)
        down = max(word.y0 - last.y1, last.y0 - word.y1) * aspect
        if texts and max(across, down) <= SEGMENT_GAP * max(thickness(word), thickness(last)):
            texts[-1].append(word)
        else:
            texts.append([word])
    return texts


def _sort_out(
    words: Sequence[Word], aspect: float
) -> tuple[list[list[Word]], list[list[Word]], list[list[Word]]]:
    """Lines, large text on lines of its own, and what is printed across them, such as "PAID".

    A title or a watermark is as high as several lines. It must not turn them into one, so
    lines are made of the other words first.
    """
    if not words:
        return [], [], []
    limit = LARGE * median_low(word.y1 - word.y0 for word in words)
    usual = [word for word in words if word.y1 - word.y0 <= limit]
    lines = _by_overlap(usual)
    of_the_larger, apart_of_them, across = _sort_out(
        [word for word in words if word.y1 - word.y0 > limit], aspect
    )
    apart = []
    for large in [*of_the_larger, *apart_of_them]:
        if any(_covers(word, other) for word in large for other in usual):
            across.append(large)
        elif line := _line_beside(large, lines, aspect):
            line += large
        else:
            apart.append(large)
    return lines, apart, across


def _by_overlap(words: Sequence[Word]) -> list[list[Word]]:
    lines: list[list[Word]] = []
    top = bottom = 0.0
    for word in sorted(words, key=lambda word: word.middle):
        overlap = min(bottom, word.y1) - max(top, word.y0)
        if lines and overlap >= 0.5 * min(bottom - top, word.y1 - word.y0):
            line = lines[-1]
            line.append(word)
            top += (word.y0 - top) / len(line)
            bottom += (word.y1 - bottom) / len(line)
        else:
            lines.append([word])
            top, bottom = word.y0, word.y1
    return lines


def _covers(word: Word, other: Word) -> bool:
    """Whether the middle of the other word lies in the box of this one."""
    return word.y0 < other.middle < word.y1 and word.x0 < (other.x0 + other.x1) / 2 < word.x1


def _middle(line: Sequence[Word]) -> float:
    return fmean(word.middle for word in line)


def _top(line: Sequence[Word]) -> float:
    return min(word.y0 for word in line)


def _line_beside(
    large: Sequence[Word], lines: Sequence[list[Word]], aspect: float
) -> list[Word] | None:
    """The line that large words belong to: a number, such as a sum, to the one at its middle,
    and a title to the one whose number follows it, as in "INVOICE No. 7"."""
    top, bottom = min(word.y0 for word in large), max(word.y1 for word in large)
    beside = [line for line in lines if top <= _middle(line) <= bottom]
    if beside and _is_number(large):
        return min(beside, key=lambda line: abs(_middle(line) - (top + bottom) / 2))
    end = max(word.x1 for word in large)
    reach = end + SEGMENT_GAP * (bottom - top) * aspect
    for line in beside:
        behind = sorted((word for word in line if word.x0 >= end), key=lambda word: word.x0)
        if behind and behind[0].x0 <= reach and _is_identifier(behind):
            return line
    return None


def _is_number(words: Sequence[Word]) -> bool:
    """Whether words are a number, maybe with a sign or a currency: "EUR 12.50"."""
    has_digit = [any(char.isdigit() for char in word.text) for word in words]
    return any(has_digit) and all(
        digit or _BESIDE_AMOUNTS.match(word.text)
        for digit, word in zip(has_digit, words, strict=True)
    )


def _is_identifier(words: Sequence[Word]) -> bool:
    """Whether a text starts like the number of a document, such as "#10442" or "No. 7"."""
    if _ABBREVIATION.match(words[0].text):
        return len(words) > 1 and any(char.isdigit() for char in words[1].text)
    return bool(_IDENTIFIER.match(words[0].text))


def _pack(word: Word) -> list[Any]:
    packed = [word.text, *(round(value, 5) for value in (word.x0, word.y0, word.x1, word.y1))]
    if word.slanted:
        return [*packed, word.confidence, word.cell, word.line, True]
    if word.line is not None:
        return [*packed, word.confidence, word.cell, word.line]
    if word.cell:
        return [*packed, word.confidence, word.cell]
    return packed if word.confidence == 1 else [*packed, word.confidence]


CLEAR = 0.92
CLEAR_ON_POOR_PAGE = 0.98
"""OCR is sure of itself even when it is wrong, so these are higher than they look. On the
development scans they catch 63 of 73 misread names and descriptions, and doubt 36 of 586
that were read right."""


def is_hard_to_read(ocr_confidence: float | None, warnings: Collection[str]) -> bool:
    """Whether a scanned page as a whole is so poor that its words can't be trusted.

    What OCR is less than 98% sure of on average had every second name misread on the
    development scans. Above that it was one of a hundred.
    """
    return ocr_confidence is not None and ocr_confidence < 0.98 and "blank" not in warnings


@dataclass(frozen=True)
class Segment:
    """Neighbouring words on one line, such as a label or one table cell."""

    words: list[Word]

    @property
    def text(self) -> str:
        return text_of(self.words)


def _is_one_amount(first: Word, second: Word, is_close: bool) -> bool:
    """Accounting formats print "-£" at the left edge of a cell and the number at the right. Three
    zeros are no amount of their own: a till may print its total in very wide digits."""
    if second.text == "000":
        return is_close and first.text[-1:].isdigit()
    return second.text[:1].isdigit() and is_signed_currency(first.text)


@dataclass(frozen=True)
class Row:
    segments: list[Segment]

    @cached_property
    def text(self) -> str:
        return "  ".join(segment.text for segment in self.segments)


@dataclass
class Page:
    number: int
    width: float
    height: float
    source: PageSource
    words: list[Word]
    label: str | None = None
    """Sheet name, for spreadsheets."""
    ocr_confidence: float | None = None
    warnings: tuple[str, ...] = ()
    turn: int = 0
    """Clockwise quarter turns, in degrees, applied to make the page upright."""
    skew: float = 0.0
    """Further counter-clockwise rotation, in degrees, applied to straighten it."""
    digit: float | None = None
    """For pages read by OCR: how wide a digit is, compared with the height of its box."""
    first_row: int | None = None
    """For spreadsheets, whose long sheets take several pages: the rows on this one."""
    last_row: int | None = None
    _rows: list[Row] | None = field(default=None, repr=False, compare=False)

    @property
    def is_scanned(self) -> bool:
        return self.source is PageSource.OCR

    @property
    def is_hard_to_read(self) -> bool:
        return is_hard_to_read(self.ocr_confidence, self.warnings)

    def is_legible(self, certainty: float) -> bool:
        """Whether a word that OCR read with this certainty can be taken for right."""
        return certainty >= (CLEAR_ON_POOR_PAGE if self.is_hard_to_read else CLEAR)

    def rows(self) -> list[Row]:
        if self._rows is None:
            self._rows = [self._row(words) for words in self.lines()]
        return self._rows

    @property
    def text(self) -> str:
        return "\n".join(row.text for row in self.rows())

    def to_json(self) -> dict[str, Any]:
        """A compact form for the database. Trailing defaults are left out of each word."""
        return {
            "number": self.number,
            "width": self.width,
            "height": self.height,
            "source": self.source.value,
            "words": [_pack(word) for word in self.words],
            "label": self.label,
            "ocr_confidence": self.ocr_confidence,
            "warnings": list(self.warnings),
            "turn": self.turn,
            "skew": self.skew,
            "digit": self.digit,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Self:
        return cls(
            number=data["number"],
            width=data["width"],
            height=data["height"],
            source=PageSource(data["source"]),
            words=[Word(*word) for word in data["words"]],
            label=data["label"],
            ocr_confidence=data["ocr_confidence"],
            warnings=tuple(data["warnings"]),
            turn=data["turn"],
            skew=data["skew"],
            digit=data.get("digit"),
        )

    def lines(self) -> list[list[Word]]:
        """The words of each line, from top to bottom, and last what is printed across others."""
        if any(word.line is not None for word in self.words):
            numbered: dict[int, list[Word]] = {}
            for word in self.words:
                numbered.setdefault(word.line or 0, []).append(word)
            return [numbered[number] for number in sorted(numbered)]
        return _in_lines(self.words, self.height / self.width)

    def _row(self, words: list[Word]) -> Row:
        words = sorted(words, key=lambda word: word.x0)
        groups = [[words[0]]]
        for previous, word in pairwise(words):
            gap = (word.x0 - previous.x1) * self.width
            heights = [(one.y1 - one.y0) * self.height for one in (previous, word)]
            if self.digit is None:
                widest = SEGMENT_GAP * max(heights)
            else:
                widest = COLUMN_GAP * self.digit * fmean(heights)
            is_apart = gap > widest and not _is_one_amount(previous, word, gap < 2 * widest)
            if word.cell or is_apart:
                groups.append([word])
            else:
                groups[-1].append(word)
        return Row([Segment(group) for group in groups])
