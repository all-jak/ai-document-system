"""Reading dates as they are printed, and admitting when they are ambiguous."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal

Order = Literal["dmy", "mdy"]

_MONTH_FIRST = frozenset({"US", "AS", "FM", "GU", "MH", "MP", "PH", "PR", "PW", "VI"})
_BOTH_WAYS = frozenset({"CA"})

_MONTH_NAMES = (
    "january janvier januar enero gennaio janeiro januari",
    "february fevrier februar febrero febbraio fevereiro februari",
    "march mars marz maerz marzo marco maart",
    "april avril abril aprile",
    "may mai mayo maggio maio mei",
    "june juin juni junio giugno junho",
    "july juillet juli julio luglio julho",
    "august aout agosto augustus",
    "september septembre septiembre settembre setembro",
    "october octobre oktober octubre ottobre outubro",
    "november novembre noviembre novembro",
    "december decembre dezember diciembre dicembre dezembro",
)
_MONTHS = {name: number for number, names in enumerate(_MONTH_NAMES, 1) for name in names.split()}

_WEEKDAY = re.compile(r"^(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+", re.IGNORECASE)
_TIME = re.compile(r"(?<![,\sT])[,\sT]+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]\.?m\.?)?$", re.IGNORECASE)
_YEAR_FIRST = re.compile(r"^(\d{4})\s?([-/.])\s?(\d{1,2})\s?\2\s?(\d{1,2})$")
_YEAR_LAST = re.compile(r"^(\d{1,2})\s?([-/.])\s?(\d{1,2})\s?\2\s?(\d{4}|\d{2})$")
_DAY_MONTH_NAME = re.compile(
    r"^(\d{1,2})(?:st|nd|rd|th|\.|º)?[\s\-/]*(?:de\s+)?([a-z]{3,})\.?,?[\s\-/]*(?:del?\s+)?(\d{4}|\d{2})$"
)
# Low-quality scans turn the comma of "May 3, 2026" into a full stop.
_MONTH_NAME_DAY = re.compile(r"^([a-z]{3,})\.?\s*(\d{1,2})(?:st|nd|rd|th)?[,.]?\s*(\d{4})$")


@dataclass(frozen=True)
class ParsedDate:
    value: date
    alternative: date | None = None
    """The other valid reading when day and month could be swapped."""


def _build(year: int, month: int, day: int) -> date | None:
    if year < 100:
        year += 2000 if year < 80 else 1900
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _month(name: str) -> int | None:
    if name in _MONTHS:
        return _MONTHS[name]
    matches = {number for full, number in _MONTHS.items() if full.startswith(name)}
    return matches.pop() if len(matches) == 1 else None


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold()


def _numeric(text: str) -> tuple[date | None, date | None, str] | None:
    """Day-first reading, month-first reading and the separator used."""
    match = _YEAR_LAST.match(text)
    if not match:
        return None
    first, separator, second, year = match.groups()
    return (
        _build(int(year), int(second), int(first)),
        _build(int(year), int(first), int(second)),
        separator,
    )


def _clean(text: str) -> str:
    text = " ".join(text.split())
    return _TIME.sub("", _WEEKDAY.sub("", text)).strip(" ,;")


def parse_date(text: str, order: Order | None = None) -> ParsedDate | None:
    """Parse one printed date, or return ``None`` if the text is not a real date."""
    text = _clean(text)
    if match := _YEAR_FIRST.match(text):
        value = _build(int(match[1]), int(match[3]), int(match[4]))
        return ParsedDate(value) if value else None

    if numeric := _numeric(text):
        day_first, month_first, separator = numeric
        if day_first and month_first and day_first != month_first:
            if order == "dmy" or (order is None and separator == "."):
                return ParsedDate(day_first)
            if order == "mdy":
                return ParsedDate(month_first)
            return ParsedDate(day_first, alternative=month_first)
        value = day_first or month_first
        return ParsedDate(value) if value else None

    plain = _plain(text)
    if match := _DAY_MONTH_NAME.match(plain):
        day, name, year = match.groups()
    elif match := _MONTH_NAME_DAY.match(plain):
        name, day, year = match.groups()
    else:
        return None
    month = _month(name)
    value = _build(int(year), month, int(day)) if month else None
    return ParsedDate(value) if value else None


_LETTER = r"[^\W\d_]"
_IN_TEXT = re.compile(
    rf"""
    (?<![\w./-])(?:
        \d{{4}}([-/.])\d{{1,2}}\1\d{{1,2}}(?=T\d|\W|$)
      | \d{{1,2}}([-/.])\d{{1,2}}\2(?:\d{{4}}(?=\d{{2}}:\d{{2}})|(?:\d{{4}}|\d{{2}})(?![-/.]?\w))
      | \d{{1,2}}(?:st|nd|rd|th|\.|º)?[\s/-]*(?:de\s+)?{_LETTER}{{3,}}\.?,?[\s/-]*(?:del?\s+)?
        (?:\d{{4}}|\d{{2}})(?!\w)
      | {_LETTER}{{3,}}\.?\s*\d{{1,2}}(?:st|nd|rd|th)?[,.]?\s*\d{{4}}(?!\w)
    )
    """,
    re.VERBOSE | re.IGNORECASE,
)


def find_dates(text: str) -> list[str]:
    """Every real date printed inside a longer text, as printed."""
    found = []
    position = 0
    while match := _IN_TEXT.search(text, position):
        if parse_date(match.group()):
            found.append(match.group())
            position = match.end()
        else:
            position = match.start() + 1
    return found


def is_printed(day: date, text: str) -> bool:
    """Whether a text prints the numbers of a day, in any order and any language.

    The month may be a word, and the year may have two digits.
    """
    numbers = Counter(map(int, re.findall(r"\d+", text)))

    def use(*spellings: int) -> bool:
        found = next((number for number in spellings if numbers[number]), None)
        numbers.subtract([] if found is None else [found])
        return found is not None

    has_name = re.search(r"[^\W\d_]{3}", text) is not None
    return use(day.year, day.year % 100) and use(day.day) and (use(day.month) or has_name)


def order_in(country: str | None) -> Order | None:
    """How a country writes 03/04/2026, by its two letters. Nothing if both ways are common."""
    code = (country or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{2}", code) or code in _BOTH_WAYS:
        return None
    return "mdy" if code in _MONTH_FIRST else "dmy"


def date_order(texts: Iterable[str]) -> Order | None:
    """Learn day/month order from dates in the document that allow only one reading."""
    seen: set[Order] = set()
    for text in texts:
        numeric = _numeric(_clean(text))
        if numeric is None:
            continue
        day_first, month_first, _ = numeric
        if day_first and not month_first:
            seen.add("dmy")
        elif month_first and not day_first:
            seen.add("mdy")
    return seen.pop() if len(seen) == 1 else None
