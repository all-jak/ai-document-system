"""Invoices come from strangers. Nothing that is printed on one may keep a worker busy for long."""

from __future__ import annotations

import importlib
import pkgutil
import random
import re
import time
from collections.abc import Callable, Iterator

import pytest

from docintel.domain.amounts import apart, parse_amount, sign_around
from docintel.domain.currency import meanings
from docintel.extraction.grounding import Grounder
from docintel.extraction.interpret import parse_quantity
from docintel.pipeline.layout import Page, PageSource, Word

PACKAGES = ("api", "domain", "extraction", "pipeline", "services")
PIECES = [
    *"aA1é-.,:/'_&%()|€#*@\t\u00a0",
    *("a ", "A ", "1 ", "a-", "a.", "a. ", "a, ", "1.", "1,", "A1", "1a", "- ", ". ", "1% "),
    *("no ", "of ", "and ", "tax ", "less ", "total ", "10.00 ", "2026-", "12/", "a@", "www."),
]
ENDS = ["", "!", "(", "1", " \x00"]


def seconds(work: Callable[[], object]) -> float:
    """How long this process works, whatever else the computer has to do meanwhile."""
    started = time.process_time()
    work()
    return time.process_time() - started


def patterns() -> Iterator[tuple[str, re.Pattern[str]]]:
    for package in PACKAGES:
        home = importlib.import_module(f"docintel.{package}")
        for module in pkgutil.walk_packages(home.__path__, f"docintel.{package}."):
            for name, value in vars(importlib.import_module(module.name)).items():
                if isinstance(value, re.Pattern) and isinstance(value.pattern, str):
                    yield f"{module.name.removeprefix('docintel.')}.{name}", value


PATTERNS = {pattern: name for name, pattern in patterns()}


@pytest.mark.parametrize("pattern", PATTERNS, ids=PATTERNS.values())
def test_no_pattern_takes_twice_as_long_for_every_further_letter(pattern: re.Pattern[str]) -> None:
    def attack(text: str) -> None:
        for look in (pattern.match, pattern.fullmatch, pattern.search):
            look(text)

    for text in (piece * 23 + end for piece in PIECES for end in ENDS):
        assert seconds(lambda text=text: attack(text)) < 0.3, repr(text)


LONGEST_CELL = 32_767
"""The most characters that a cell of a workbook holds."""


@pytest.mark.parametrize(
    "read",
    [
        parse_amount,
        apart,
        meanings,
        pytest.param(lambda text: parse_quantity(text, None), id="parse_quantity"),
        pytest.param(lambda text: sign_around(text, text), id="sign_around"),
    ],
)
@pytest.mark.parametrize("start", ["", "1 "])
def test_a_full_cell_is_read_without_delay(read: Callable[[str], object], start: str) -> None:
    for text in ((start + piece * LONGEST_CELL)[:LONGEST_CELL] for piece in (" ", *PIECES)):
        for end in ("", "%"):
            assert seconds(lambda text=text + end: read(text)) < 0.5, repr(text[:20] + end)


def page_of(lines: list[list[str]], source: PageSource) -> Page:
    """Every text of a line in a column of its own, however many there are."""
    height = 0.9 / len(lines)
    words = []
    for row, texts in enumerate(lines):
        top, width = row * height, 0.9 / len(texts)
        for column, text in enumerate(texts):
            if not text:
                continue
            left = column * width
            cell = f"A{row}" if source is PageSource.SHEET else None
            box = (left, top, left + 0.8 * width, top + 0.8 * height)
            words.append(Word(text, *box, cell=cell))
    return Page(1, 600, 850, source, words)


chance = random.Random(1)
NAMES = ["alpha", "beta", "steel", "oak", "service", "parts", "paper", "cable"]
PAGES = {
    "a word of a hundred thousand digits": [["1" * 100_000], ["Total", "12.00"]],
    "a word of a hundred thousand letters": [["a" * 100_000], ["Total", "12.00"]],
    "a line of three thousand words": [chance.choices(NAMES, k=3000)],
    "a thousand sums": [["Total", f"{at}.50", "Tax", f"{at}.25"] for at in range(1000)],
    "a thousand labels without a value": [["Total", "Tax", "Date", "Bill to", "From"]] * 1000,
    "a thousand lines of words": [chance.choices(NAMES, k=5) for _ in range(1000)],
    "a list of two hundred columns": [chance.choices(NAMES, k=200) for _ in range(20)],
    "a thousand times the same label": [["customer"] * 1000],
    "one text of a thousand labels": [["customer " * 1000], ["Total", "12.00"]],
    "thirty columns of prices": [
        ["Description", *["Price"] * 30],
        *[["paper", *["2.00"] * 30]] * 10,
    ],
    "items with fifty lines of text between them": [
        ["Description", "Quantity", "Price", "Amount"],
        *[*[["some words of it", "", "", ""]] * 50, ["paper", "2", "3.50", "7.00"]] * 6,
    ],
    "an item with three thousand lines of text": [
        ["Description", "Quantity", "Price", "Amount"],
        ["paper", "2", "3.50", "7.00"],
        *[["some words of it", "", "", ""]] * 3000,
    ],
    "a thousand items": [
        ["Description", "Quantity", "Price", "Amount"],
        *([name, "2", "3.50", "7.00"] for name in chance.choices(NAMES, k=1000)),
    ],
}


@pytest.mark.parametrize("source", PageSource)
@pytest.mark.parametrize("lines", PAGES.values(), ids=PAGES)
def test_a_page_with_far_too_much_on_it_is_searched_all_the_same(
    lines: list[list[str]], source: PageSource
) -> None:
    """The time may grow with the number of words, but not with its square."""
    page = page_of(lines, source)

    def look() -> None:
        grounder = Grounder([page])
        first = " ".join(filter(None, lines[0]))
        for text in ("1", "not there", f"{first} not there", " ".join([first] * 10)):
            for line in (1, len(lines) // 2):
                grounder.find(text, line)

    assert seconds(look) < 4


def test_a_text_that_could_go_on_in_many_ways_is_not_tried_in_all_of_them() -> None:
    page = page_of([["one", "one"]] * 60, PageSource.TEXT)
    assert seconds(lambda: Grounder([page]).find("one " * 40 + "two", 1)) < 2
