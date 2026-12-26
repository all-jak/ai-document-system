"""Checking that what the AI model answers is really printed in the document.

The model copies text and names the line it came from. Nothing it returns is taken for certain
unless that text is found on the pages, and what is kept is the printed text with its position,
not the model's copy of it. Only the spaces that OCR lost come from the model.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
from itertools import accumulate

from rapidfuzz import fuzz

from docintel.domain.amounts import parse_rate, sign_around
from docintel.extraction.readings import Reading
from docintel.pipeline.layout import Box, Page, Word, cover, text_of

ELSEWHERE = 0.8
"""Confidence in a value that is printed, but not on the line the model named."""
MISREAD = 0.5
"""Confidence in a value that differs from the scanned text by a character or so."""
_SAME = str.maketrans({"’": "'", "‘": "'", "`": "'", "´": "'", "“": '"', "”": '"', "−": "-"})
_ONE_MARK = str.maketrans({",": ".", "'": "."})
_MARK = re.compile(r"[.,'’‘`´]")
_DASHES = re.compile(r"[\u2010-\u2015]")
_DASH = re.compile(r"^[-\u2010-\u2015−]$")
_CLOSE_ENOUGH = 85
_SHORTEST_GUESS, _LONGEST_GUESS = 4, 500
"""In a shorter text, one wrong character changes too much. A longer one is on no single line, and
comparing it would take long."""
_LINES_ABOVE = 2
"""How far above the line that was named a text may begin."""
_LINES_BELOW = 2
"""How far down a text may go on. The columns beside it can have a line in between."""
_BESIDE = 2
"""How many characters next to a text tell whether it goes on there."""

type _Place = tuple[int, int]
"""The number of a word, and of a character in it."""


def _letters(text: str) -> Iterator[tuple[str, int]]:
    """Comparable characters with the position each one came from. Spaces are dropped."""
    for index, char in enumerate(_DASHES.sub("-", text.translate(_SAME))):
        for letter in unicodedata.normalize("NFKC", char).casefold():
            if not letter.isspace():
                yield letter, index


@lru_cache(maxsize=4096)
def _squash(text: str) -> str:
    return "".join(letter for letter, _ in _letters(text))


@dataclass(frozen=True)
class _Words:
    """Words side by side. Their comparable characters are worked out only once."""

    words: Sequence[Word]

    @cached_property
    def _spread(self) -> tuple[str, list[_Place]]:
        letters: list[str] = []
        places: list[_Place] = []
        for number, word in enumerate(self.words):
            for letter, index in _letters(word.text):
                letters.append(letter)
                places.append((number, index))
        return "".join(letters), places

    @property
    def letters(self) -> str:
        return self._spread[0]

    @cached_property
    def with_one_mark(self) -> str:
        """The letters with a dot for every comma. In a blurred picture they look the same."""
        return self.letters.translate(_ONE_MARK)

    @property
    def places(self) -> list[_Place]:
        """Where each of the letters stands."""
        return self._spread[1]

    def ends(self, shorter_than: int) -> Iterator[tuple[int, str]]:
        """The letters from a word to the end of the line, for every word that may be meant."""
        for at, (number, _) in enumerate(self.places):
            is_start = at == 0 or self.places[at - 1][0] != number
            if is_start and len(self.letters) - at < shorter_than:
                yield number, self.letters[at:]

    def is_beside(self, other: _Words) -> bool:
        left, right = self.words[0].x0, self.words[-1].x1
        return left > other.words[-1].x1 or right < other.words[0].x0


@dataclass(frozen=True)
class _Line:
    page: Page
    columns: list[_Words]

    @cached_property
    def whole(self) -> _Words:
        return _Words([word for column in self.columns for word in column.words])

    @cached_property
    def was_recognised(self) -> bool:
        """Whether OCR read it, on a scan or on a picture that a digital page has."""
        return self.page.is_scanned or any(word.confidence < 1 for word in self.whole.words)


class Grounder:
    """The lines of a document, numbered the way they are shown to the model."""

    def __init__(self, pages: Sequence[Page]) -> None:
        self._lines: list[_Line] = []
        parts = []
        for page in pages:
            parts.append(f'<page number="{page.number}">')
            for row in page.rows():
                columns = [_Words(segment.words) for segment in row.segments]
                self._lines.append(_Line(page, columns))
                parts.append(f"{len(self._lines)}: {row.text}")
            parts.append("</page>")
        self.listing = "\n".join(parts)

    def __len__(self) -> int:
        """How many lines there are."""
        return len(self._lines)

    def find(
        self,
        text: str,
        line: int,
        *,
        whole: bool = False,
        numeric: bool = False,
        amount: bool = False,
        among: Sequence[int] | None = None,
    ) -> Reading | None:
        """Where the text is printed, or ``None`` if it is not in the document.

        ``whole`` refuses a match that is only part of an identifier. What is ``numeric`` may have
        other marks where OCR read it. So may an ``amount``, which also comes with the sign it is
        printed with, whether the text has it or not. ``among`` are the only lines that the text
        may begin on, in the order in which they are looked through.
        """
        wanted = _squash(text)
        if not wanted:
            return None
        for number in self.around(line) if among is None else among:
            candidate = self._lines[number - 1]
            if words := _exact(candidate.whole, wanted, whole, amount):
                weight = 1.0 if number == line else ELSEWHERE
                found = _as_reading(words, candidate.page, weight)
                if candidate.was_recognised and "".join(text.split()) == found.text.replace(
                    " ", ""
                ):
                    return replace(found, text=" ".join(text.split()))
                return found
        starts = self.around(line, by=_LINES_ABOVE) if among is None else among
        nearby = self.around(line, by=1) if among is None else among
        if numeric or amount:
            alike = self._with_other_marks(text, wanted, nearby, amount)
            if alike:
                return alike
        return self._going_on_below(text, wanted, starts, whole) or self._misread(
            text, wanted, nearby
        )

    def rate(
        self, text: str, among: Iterable[int], taken: Collection[Box | None]
    ) -> Reading | None:
        """A percentage that is known by its number: in many tables only the heading has the sign.

        What stands at the places that are ``taken`` was read as something else.
        """
        wanted = parse_rate(text)
        if wanted is None:
            return None
        for line in (self._lines[number - 1] for number in among):
            for word in line.whole.words:
                is_taken = any(_is_in(word, box) for box in taken if box)
                if parse_rate(word.text) == wanted and not is_taken:
                    return _as_reading([word], line.page)
        return None

    def around(self, line: int, by: int | None = None) -> list[int]:
        """The numbers of the lines, or of those not further away from one, the nearest first."""
        every = range(1, len(self._lines) + 1)
        near = every if by is None else (one for one in every if abs(one - line) <= by)
        return sorted(near, key=lambda number: abs(number - line))

    def count(self, texts: Iterable[str], line: int) -> int:
        """How many of the texts are printed on a line, whatever OCR took their marks for."""
        words, was_recognised = self._lines[line - 1].whole, self._lines[line - 1].was_recognised
        found = (_exact(words, _squash(text), False, alike=was_recognised) for text in texts)
        return sum(one is not None for one in found)

    def seen(self, text: str, line: int) -> Reading | None:
        """What the model saw on that line in the picture of a scan, although the recognised text
        doesn't have it."""
        if not 1 <= line <= len(self._lines) or not self._lines[line - 1].page.is_scanned:
            return None
        page, words = self._lines[line - 1].page, self._lines[line - 1].whole.words
        doubt = "Read from the picture only. Please compare it with the page."
        return _guess(text, page, words, doubt)

    def _going_on_below(
        self, text: str, wanted: str, starts: Iterable[int], whole: bool
    ) -> Reading | None:
        """A text that takes several lines, as long names do, maybe with other columns beside it."""
        tried: set[tuple[int, int, int]] = set()
        for index in (number - 1 for number in starts):
            for column in self._lines[index].columns:
                for start, letters in column.ends(len(wanted)):
                    if not wanted.startswith(letters):
                        continue
                    if rest := self._below(index, column, wanted[len(letters) :], whole, tried):
                        words = [*column.words[start:], *rest]
                        found = _as_reading(words, self._lines[index].page)
                        return replace(found, text=" ".join(text.split()))
        return None

    def _below(
        self, index: int, column: _Words, wanted: str, whole: bool, tried: set[tuple[int, int, int]]
    ) -> list[Word] | None:
        """The words that make up the rest of a text, in the same column of the next lines.

        On a page that says the same over and over, a text can go on in countless ways. None of
        them is ``tried`` twice.
        """
        page = self._lines[index].page
        ways: list[tuple[int, _Words, str, list[Word]]] = [(index, column, wanted, [])]
        while ways:
            index, above, rest, found = ways.pop()
            for number in range(index + 1, min(index + 1 + _LINES_BELOW, len(self._lines))):
                columns = self._lines[number].columns if self._lines[number].page is page else ()
                for place, below in enumerate(columns):
                    if below.is_beside(above) or (number, place, len(rest)) in tried:
                        continue
                    tried.add((number, place, len(rest)))
                    if below.letters.startswith(rest) and (last := _exact(below, rest, whole)):
                        return [*found, *last]
                    if rest.startswith(below.letters):
                        left = rest[len(below.letters) :]
                        ways.append((number, below, left, [*found, *below.words]))
        return None

    def _with_other_marks(
        self, text: str, wanted: str, nearby: Iterable[int], amount: bool
    ) -> Reading | None:
        """In what OCR read, a number that has the same digits but a dot in place of a comma.

        Two have read its digits then. A sum has to prove that the marks are right.
        """
        for candidate in (self._lines[number - 1] for number in nearby):
            if not candidate.was_recognised:
                continue
            if words := _exact(candidate.whole, wanted, False, amount, alike=True):
                printed, seen = text_of(words), _MARK.findall(text)
                if len(_MARK.findall(printed)) == len(seen):
                    marks = iter(seen)
                    printed = _MARK.sub(lambda _, marks=marks: next(marks), printed)
                return _guess(printed, candidate.page, words)
        return None

    def _misread(self, text: str, wanted: str, nearby: Iterable[int]) -> Reading | None:
        """In what OCR read, accept what differs from the text by about one character."""
        if not _SHORTEST_GUESS <= len(wanted) <= _LONGEST_GUESS:
            return None
        for candidate in (self._lines[number - 1] for number in nearby):
            if not candidate.was_recognised:
                continue
            line_of = candidate.whole
            found = fuzz.partial_ratio_alignment(
                wanted, line_of.letters, score_cutoff=_CLOSE_ENOUGH
            )
            if found and found.dest_end > found.dest_start:
                first, last = line_of.places[found.dest_start], line_of.places[found.dest_end - 1]
                words = line_of.words[first[0] : last[0] + 1]
                doubt = f"Unclear print: “{text_of(words)}”."
                return _guess(text, candidate.page, words, doubt)
        return None


def _is_in(word: Word, box: Box) -> bool:
    left, top, right, bottom = box
    return left <= (word.x0 + word.x1) / 2 <= right and top <= word.middle <= bottom


def _as_reading(words: Iterable[Word], page: Page, weight: float = 1.0) -> Reading:
    """Printed words, as certain as the least legible of them."""
    chosen = list(words)
    legibility = min(word.confidence for word in chosen)
    return Reading(
        text=text_of(chosen),
        page=page.number,
        box=cover(chosen),
        cell=chosen[0].cell,
        confidence=round(weight * legibility, 4),
        legibility=legibility,
    )


def _guess(text: str, page: Page, words: Sequence[Word], doubt: str | None = None) -> Reading:
    """The model's own words for what is printed at a place."""
    return Reading(
        text=" ".join(text.split()),
        page=page.number,
        box=cover(words),
        cell=words[0].cell,
        confidence=MISREAD,
        legibility=MISREAD,
        doubt=doubt,
    )


def _exact(
    among: _Words, wanted: str, whole: bool, amount: bool = False, *, alike: bool = False
) -> list[Word] | None:
    """The words that are the text. If its marks are ``alike``, a comma may be a dot there."""
    words, letters = among.words, among.letters
    if alike:
        letters, wanted = among.with_one_mark, wanted.translate(_ONE_MARK)
    start = letters.find(wanted)
    while start >= 0:
        first, last = among.places[start], among.places[start + len(wanted) - 1]
        before = words[first[0]].text[max(first[1] - _BESIDE, 0) : first[1]]
        after = words[last[0]].text[last[1] + 1 : last[1] + 1 + _BESIDE]
        if _is_separate(before, wanted, after, whole):
            return _cut(words, *(_with_sign(words, first, last) if amount else (first, last)))
        start = letters.find(wanted, start + 1)
    return None


_JOINS_BEFORE = re.compile(r"\d[.,']?$")
_JOINS_AFTER = re.compile(r"^[.,']?\d")
_NO_SPACES = re.compile(
    r"[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3005-\u3007\u3040-\u30ff\u31f0-\u31ff"
    r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f\U00020000-\U0003ffff]"
)
"""Thai, Lao, Burmese, Khmer, Japanese and Chinese are written without spaces between the words, so
any of their characters may be the first or the last one of a word."""


def _is_separate(before: str, wanted: str, after: str, whole: bool) -> bool:
    """Whether the text stands on its own rather than inside a longer number or word."""
    if _NO_SPACES.match(before[-1:]) or (_NO_SPACES.match(wanted) and not whole):
        before = ""
    if _NO_SPACES.match(after) or (_NO_SPACES.match(wanted[-1]) and not whole):
        after = ""
    if whole:
        return not re.search(r"(?:\w[-/_]?|\d\.)$", before) and not re.search(
            r"^(?:[-/_]?\w|\.\d)", after
        )
    if wanted[0].isdigit() and _JOINS_BEFORE.search(before):
        return False
    if wanted[-1].isdigit() and _JOINS_AFTER.search(after):
        return False
    if wanted[0].isalpha() and before[-1:].isalpha():
        return False
    return not (wanted[-1].isalpha() and after[:1].isalpha())


def _with_sign(words: Sequence[Word], first: _Place, last: _Place) -> tuple[_Place, _Place]:
    """The first and last character of an amount, or of the sign in front of it or behind."""
    line = text_of(words)
    starts = list(accumulate((len(word.text) + 1 for word in words[:-1]), initial=0))
    start, stop = starts[first[0]] + first[1], starts[last[0]] + last[1] + 1
    before, after = sign_around(line[:start], line[stop:])

    def place(index: int) -> _Place:
        word = bisect_right(starts, index) - 1
        return word, index - starts[word]

    opening = place(start - before)
    if before and _is_a_dash_between(words, opening[0]):
        return first, last
    return opening, place(stop + after - 1)


def _is_a_dash_between(words: Sequence[Word], index: int) -> bool:
    """Whether a word is the dash of "Office chair - 120.00" rather than a minus sign, which
    is closer to its amount than to the text in front."""
    if index == 0 or index + 1 == len(words) or not _DASH.match(words[index].text):
        return False
    gap = words[index].x0 - words[index - 1].x1
    return gap < 2 * (words[index + 1].x0 - words[index].x1)


def _cut(words: Sequence[Word], first: _Place, last: _Place) -> list[Word]:
    """The words of a match, without what touches it at either end."""
    chosen = list(words[first[0] : last[0] + 1])
    end = last[1] + 1
    final = chosen[-1]
    if end < len(final.text):
        x1 = final.x0 + (final.x1 - final.x0) * end / len(final.text)
        chosen[-1] = replace(final, text=final.text[:end], x1=x1)
    start = first[1]
    if start:
        opening, full = chosen[0], words[first[0]]
        x0 = full.x0 + (full.x1 - full.x0) * start / len(full.text)
        chosen[0] = replace(opening, text=opening.text[start:], x0=x0)
    return chosen
