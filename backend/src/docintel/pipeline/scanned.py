"""Where the words of a scanned line stand.

The recogniser reads a line in small steps and tells at which of them it saw each character.
The box around a line doesn't say where its text begins, because it reaches beyond it, and two
columns that stand close together often share one box. The places of the characters show both.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from statistics import fmean, median
from typing import NamedTuple

_BREADTHS = {
    0.5: ".,:;'`|!iIjl·",
    0.65: 'ftr()[]{}-/\\"*°',
    1.25: "ABCDEFGHKLNOPQRSTUVXYZ&",
    1.55: "mwMW%@",
}
_BREADTH = {char: breadth for breadth, chars in _BREADTHS.items() for char in chars}
"""How wide characters usually are, compared with a digit."""
COLUMN_GAP = 1.7
"""Words with more room than this between them, in digits, belong to different columns. This agrees
with the digital originals of the development scans in all but 300 of 38,500 pairs of words, most
of them labels such as "To:" that are close to their value."""
_GAP_AT_START = 0.5
"""The same where a word is likely to begin: at letters behind a number, and at a capital behind a
small letter or a full stop. Inside of words such as "500ml" and "GmbH" there is less."""
_NUMBER = re.compile(r"\d(?:[\d.,]*\d)?")
_LETTERS = re.compile(r"[^\W\d_]{2}")
_CONTRAST, _EVEN = 0.7, 0.3
"""How much more room wide letters take than narrow ones, compared with their usual breadths. On the
development scans it was 0.44 to 0.86, but 0.02 at most on those from a typewriter, and 0.15 to 0.53
on forms that a typewriter has filled in."""
_ENOUGH_LETTERS = 3
_LEAN = 0.4
"""What is known of the typeface counts as much as some ten letters of a line do."""
_TRUST = 5
"""A line's own letters tell as much about the width of a digit as the rest of its page does if
they are as wide as this many digits."""


@dataclass(frozen=True, slots=True)
class ScannedLine:
    """A line of text as the recogniser made it out."""

    text: str
    certainty: float
    middles: tuple[float, ...]
    """Where every character other than a space stands, as a share of the line's length."""
    height: float
    """How high the box around the line is, as a share of its length."""


@dataclass(frozen=True, slots=True)
class ScannedWord:
    """A word of a line. Its ends are shares of the line's length."""

    text: str
    start: float
    end: float


@dataclass(frozen=True, slots=True)
class Typeface:
    """What the lines of a page have in common."""

    contrast: float = _CONTRAST
    """How much more room wide letters take than narrow ones. All take the same if a typewriter
    printed them, and most tills."""
    digit: float = 0.37
    """How wide a digit is, compared with the height of the box around its line."""


class _Glyph(NamedTuple):
    char: str
    place: float
    breadth: float


type _Step = tuple[float, float]
"""From the middle of one character to that of the next: how far it is, and how far it would be if
a digit were 1 wide."""


def words_in(line: ScannedLine, typeface: Typeface = Typeface()) -> list[ScannedWord]:
    """The words of a line, also those whose space was overlooked."""
    words = _measured(line, typeface.contrast)
    digit = typeface.digit * line.height
    if _is_spaced_out(line.text):
        words = [[glyph for word in words for glyph in word]]
    else:
        digit = _width_of_a_digit(_steps(words), digit)
    return [_word(part, digit) for word in words for part in _take_apart(word, digit)]


def typeface_of(lines: Sequence[ScannedLine]) -> Typeface:
    contrast = _contrast((word for line in lines for word in _glyphs(line)), _CONTRAST)
    widths: list[float] = []
    for line in lines:
        for word in _measured(line, contrast):
            if steps := _steps([word]):
                digit = sum(step for step, _ in steps) / sum(breadth for _, breadth in steps)
                widths += [digit / line.height] * len(steps)
    return Typeface(contrast, median(widths)) if widths else Typeface(contrast)


def _is_spaced_out(text: str) -> bool:
    """Whether there is a space behind nearly every character: "T O T A L"."""
    parts = text.split()
    whole = "".join(parts)
    singles = sum(len(part) == 1 for part in parts)
    return singles >= 3 and len(whole) - singles <= 2 and (whole.isalpha() or whole.isdigit())


def _measured(line: ScannedLine, contrast: float) -> list[list[_Glyph]]:
    """The words that were read. A form in one typeface may be filled in with another."""
    words = _glyphs(line)
    if _contrast(words, contrast) > _EVEN:
        return words
    return [[glyph._replace(breadth=1.0) for glyph in word] for word in words]


def _contrast(words: Iterable[Sequence[_Glyph]], known: float) -> float:
    """How much more room wide letters take than narrow ones. The recogniser sees the letters in
    coarse steps, so a few of them add little to what is ``known``."""
    shared, usual = _LEAN * known, _LEAN
    for word in words:
        steps = _steps([word])
        if len(steps) >= _ENOUGH_LETTERS:
            step, breadth = fmean(step for step, _ in steps), fmean(breadth for _, breadth in steps)
            shared += sum((one / step - 1) * (other / breadth - 1) for one, other in steps)
            usual += sum((other / breadth - 1) ** 2 for _, other in steps)
    return shared / usual


def _glyphs(line: ScannedLine) -> list[list[_Glyph]]:
    places = iter(line.middles)
    return [
        [_Glyph(char, next(places), _breadth(char)) for char in word] for word in line.text.split()
    ]


def _steps(words: Iterable[Sequence[_Glyph]]) -> list[_Step]:
    return [
        (glyph.place - previous.place, (glyph.breadth + previous.breadth) / 2)
        for word in words
        for previous, glyph in pairwise(word)
    ]


def _width_of_a_digit(steps: Sequence[_Step], known: float) -> float:
    """``known`` is what the whole page says. The few letters of a line are not enough to go by."""
    usual = max(known, median(step / breadth for step, breadth in steps)) if steps else known
    close = [(step, breadth) for step, breadth in steps if step <= 1.6 * usual * breadth]
    close.append((_TRUST * known, _TRUST))
    return sum(step for step, _ in close) / sum(breadth for _, breadth in close)


def _take_apart(word: Sequence[_Glyph], digit: float) -> list[Sequence[_Glyph]]:
    text = "".join(glyph.char for glyph in word)
    parts, start = [], 0
    for index, (previous, glyph) in enumerate(pairwise(word), 1):
        room = glyph.place - previous.place - digit * (glyph.breadth + previous.breadth) / 2
        if room > digit * (_GAP_AT_START if _may_start(text, start, index) else COLUMN_GAP):
            parts.append(word[start:index])
            start = index
    return [*parts, word[start:]]


def _may_start(text: str, start: int, index: int) -> bool:
    """Whether a new word is likely to begin here rather than in the middle of one."""
    previous = text[index - 1]
    if text[index].isupper() and (previous.islower() or previous in ".:,;)"):
        return True
    return bool(_NUMBER.fullmatch(text, start, index) and _LETTERS.match(text, index))


def _word(word: Sequence[_Glyph], digit: float) -> ScannedWord:
    first, last = word[0], word[-1]
    return ScannedWord(
        "".join(glyph.char for glyph in word),
        max(first.place - digit * first.breadth / 2, 0.0),
        min(last.place + digit * last.breadth / 2, 1.0),
    )


@lru_cache(maxsize=1024)
def _breadth(char: str) -> float:
    return _BREADTH.get(unicodedata.normalize("NFD", char)[0], 1.0)
