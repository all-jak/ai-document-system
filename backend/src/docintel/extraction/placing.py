"""Which lines of a document belong to each of its line items.

The model names one line for an item. Beside a long description its numbers may stand further
down, and a model that counts lines is sometimes off by one. So every item is placed on the line
that holds most of its values, in printed order, and owns the lines from there to the next item.
What stands beside another item is not taken for its own.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import groupby

MISCOUNTED_BY = 3
"""How many lines the model may be off."""
REACH = 40
"""How many lines an item may take."""

type Count = Callable[[int, int], int]
"""How many values of an item, given by its index, stand on a line."""


@dataclass(frozen=True)
class Place:
    """Where the values of an item may be: the numbers of lines, the likeliest first."""

    numbers: list[int]
    description: list[int]


def place_items(
    named: Sequence[int], others: Iterable[int], last: int, count: Count
) -> list[Place]:
    """``named`` are the lines that the model gave for the items, and ``others`` those that it
    gave for what is no item, such as the totals. ``last`` is the last line of the document."""
    if not last:
        return [Place([], [])] * len(named)
    order = sorted(range(len(named)), key=lambda index: named[index])
    lines = [min(max(named[index], 1), last) for index in order]
    stops = sorted({*others} - {*lines})
    counted = cache(lambda number, line: count(order[number], line))
    homes = _homes(lines, stops, last, counted)

    groups = [(home, list(group)) for home, group in groupby(range(len(lines)), homes.__getitem__)]
    above = [0, *(home for home, _ in groups)]
    starts = [
        max(min(home, *(lines[number] for number in group)), above[at] + 1)
        for at, (home, group) in enumerate(groups)
    ]
    places: dict[int, Place] = {}
    for at, (home, group) in enumerate(groups):
        below = [*starts[at + 1 : at + 2], *(stop for stop in stops if stop > home), last + 1]
        end = min(*below, home + REACH)
        for number in group:
            line = lines[number]
            own = range(max(starts[at] - 1, above[at] + 1), end)
            around = range(max(line - REACH, above[at] + 1), end)
            places[order[number]] = Place(
                numbers=sorted(own, key=lambda n: (n != home, -counted(number, n), abs(n - home))),
                description=sorted(around, key=lambda n: abs(n - line)),
            )
    return [places[index] for index in range(len(named))]


@dataclass(frozen=True)
class _Way:
    """One way to place the first items: the line of the last one, and how well they all fit."""

    home: int = 0
    found: int = 0
    moved: int = 0
    before: _Way | None = None


def _homes(lines: Sequence[int], stops: Sequence[int], last: int, count: Count) -> list[int]:
    """A line for each item, so that as many values as possible are found where they should be.

    The lines are in printed order. Only items that the model put on one line may share it.
    """
    ways = [_Way()]
    for number, line in enumerate(lines):
        shares = number > 0 and lines[number - 1] == line
        ways = [
            _Way(home, way.found + count(number, home), way.moved + abs(home - line), way)
            for home in _candidates(line, [*lines, *stops], stops, last)
            if (way := _best(way for way in ways if way.home < home + shares))
        ]
    homes: list[int] = []
    way = _best(ways)
    while way and way.before:
        homes.append(way.home)
        way = way.before
    return homes[::-1]


def _best(ways: Iterable[_Way]) -> _Way | None:
    return max(ways, key=lambda way: (way.found, -way.moved), default=None)


def _candidates(line: int, named: Sequence[int], stops: Sequence[int], last: int) -> Iterable[int]:
    """The lines near the one that was named, and all from there to the next one."""
    following = min((other for other in named if other > line), default=last + 1)
    end = max(line + MISCOUNTED_BY, min(following - 1, line + REACH))
    around = range(max(line - MISCOUNTED_BY, 1), min(end, last) + 1)
    return [home for home in around if home not in stops]
