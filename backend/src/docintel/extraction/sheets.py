"""Understanding a sheet of a workbook, or a CSV file.

A list of invoices can have thousands of rows. The AI model sees the first and the last ones,
those that differ from most others, and examples of every kind, and says what the columns hold.
The rows are then copied by :mod:`docintel.extraction.ledger`, so a long list takes one question,
and no number in it is ever typed by a model.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator, Sequence

from pydantic import BaseModel

from docintel.extraction.ai import Assistant, Task, prompt
from docintel.extraction.answers import ListAnswer, ListCurrency, SheetAnswer
from docintel.pipeline.spreadsheet import Cell, Sheet, address_of, column_of, row_of

PLAN = Task("sheet", prompt("sheet"), SheetAnswer)

_ALL_OF_THEM = 150
"""A sheet with no more rows than this is shown completely."""
_AT_THE_TOP, _AT_THE_END, _EXAMPLES = 30, 5, 3
_LONGEST_CELL = 60
_MOST_TEXT = 60_000
"""Characters. Only very wide sheets come to so many."""
_SEVERAL = ("tax", "tax_rate", "charges", "item_tax", "item_tax_rate")
"""What may stand in several columns, which are added up."""
_TELLING = ("invoice_number", "subtotal", "total", "item_net_amount", "item_gross_amount")

type _Shape = tuple[str, ...]


def read_plan(assistant: Assistant, sheet: Sheet) -> SheetAnswer:
    """What is in a sheet. In the end, ``other_rows`` are all that hold no invoice, and not only
    those that the model has seen."""
    shapes = [_shape(row) for row in sheet.rows]
    lines = _excerpt(sheet, shapes)
    last_column = address_of(0, max(map(len, shapes)) - 1)[:-1]
    name = f"Sheet “{sheet.name}”" if sheet.name else "A CSV file"
    title = f"{name} with {len(shapes)} rows and the columns A to {last_column}:"
    check = _Check(sheet, shapes, {*lines})
    answer = check.tidy(
        assistant.ask(PLAN, "\n".join([title, *_joined(lines, shapes)]), check=check)
    )
    if answer.kind != "list":
        return answer.model_copy(update={"lists": [], "other_rows": []})
    others = _others(sheet, shapes, answer, {*lines})
    return answer.model_copy(update={"other_rows": others})


# --- What the model is shown -------------------------------------------------------


def _shape(row: Sequence[Cell]) -> _Shape:
    """Which cells of a row are filled, and whether with letters, digits or both."""
    kinds = [_kind(cell.text) for cell in row]
    while kinds and not kinds[-1]:
        kinds.pop()
    return tuple(kinds)


def _kind(text: str) -> str:
    has_letters = text.upper() != text.lower()
    has_digits = any(digit in text for digit in "0123456789")
    return "a" * has_letters + "0" * has_digits or "." * bool(text)


def _excerpt(sheet: Sheet, shapes: Sequence[_Shape]) -> dict[int, str]:
    """The rows to show, by their number."""
    lines: dict[int, str] = {}
    length = 0
    for row in _wanted(shapes):
        if row in lines:
            continue
        line = f"{row}: " + " | ".join(_cells(sheet.rows[row - 1]))
        length += len(line) + 1
        if length > _MOST_TEXT:
            break
        lines[row] = line
    return dict(sorted(lines.items()))


def _wanted(shapes: Sequence[_Shape]) -> Iterator[int]:
    """The numbers of the rows that say most about a sheet, the most important ones first."""
    filled = [row for row, shape in enumerate(shapes, 1) if shape]
    yield from filled[-1:]
    if len(filled) <= _ALL_OF_THEM:
        yield from filled
        return
    yield from filled[:_AT_THE_TOP]
    yield from filled[-_AT_THE_END:]
    alike: defaultdict[_Shape, list[int]] = defaultdict(list)
    for row in filled:
        alike[shapes[row - 1]].append(row)
    places = _ALL_OF_THEM - _AT_THE_TOP - _AT_THE_END
    for example in range(_EXAMPLES):
        for rows in sorted(alike.values(), key=len, reverse=True)[:places]:
            yield rows[example * (len(rows) - 1) // (_EXAMPLES - 1)]
        places -= len(alike)
        if places <= 0:
            return
    # What is rare is most likely to be something else, so no such row should go unseen.
    for rows in sorted(alike.values(), key=len):
        places -= len(rows)
        if places < 0:
            return
        yield from rows


def _cells(row: Sequence[Cell]) -> Iterator[str]:
    for column, cell in enumerate(row):
        if cell.text:
            is_long = len(cell.text) > _LONGEST_CELL
            shown = f"{cell.text[:_LONGEST_CELL]}…" if is_long else cell.text
            yield f"{address_of(0, column)[:-1]}={shown}"


def _joined(lines: dict[int, str], shapes: Sequence[_Shape]) -> Iterator[str]:
    """The rows, with a sign where others are left out."""
    before = 0
    for row, line in lines.items():
        if any(shapes[before : row - 1]):
            yield "…"
        yield line
        before = row


# --- What it answers ---------------------------------------------------------------


def _of_invoices(shapes: Sequence[_Shape], answer: SheetAnswer, shown: set[int]) -> set[_Shape]:
    """How the rows are filled that the model has seen and takes for invoices."""
    first, others = answer.lists[0].first_row, {*answer.other_rows}
    return {shapes[row - 1] for row in shown if row >= first and row not in others}


def _others(
    sheet: Sheet, shapes: Sequence[_Shape], answer: SheetAnswer, shown: set[int]
) -> list[int]:
    """All rows without an invoice: those that were named, and those that say the same.

    A row that the model has not seen is only left out if every row it saw with the same cells
    filled holds no invoice, and if it begins or ends with a word that one of them begins or
    ends with, such as "Total May" and "Total June". Any other may be an invoice of which
    something is missing, and a person has to see that.
    """
    named = {*answer.other_rows}
    rows = range(answer.lists[0].first_row, len(shapes) + 1)
    invoices = _of_invoices(shapes, answer, shown)
    said: defaultdict[_Shape, set[str]] = defaultdict(set)
    for row in rows:
        if row in named and shapes[row - 1] not in invoices:
            said[shapes[row - 1]] |= _label(sheet.rows[row - 1])

    def says_the_same(row: int) -> bool:
        words = said.get(shapes[row - 1])
        return bool(words) and not words.isdisjoint(_label(sheet.rows[row - 1]))

    return [row for row in rows if (row in named if row in shown else says_the_same(row))]


def _label(row: Sequence[Cell]) -> set[str]:
    """The first and the last word of the first text in a row. One without any text has ""."""
    for cell in row:
        if words := re.findall(r"[^\W\d_]+", cell.text.casefold()):
            return {words[0], words[-1]}
    return {""}


def _in_capitals(answer: SheetAnswer) -> SheetAnswer:
    """The same with columns, cells and codes written as they are everywhere else."""

    def written[T: BaseModel](part: T, *names: str) -> T:
        return part.model_copy(update={name: getattr(part, name).strip().upper() for name in names})

    lists = [
        one.model_copy(
            update={
                "columns": [written(column, "column") for column in one.columns],
                "currencies": [written(sign, "cell", "code") for sign in one.currencies],
            }
        )
        for one in answer.lists
    ]
    return answer.model_copy(update={"lists": lists})


class _Check:
    """Says what can't be right about an answer, whatever the sheet is about."""

    def __init__(self, sheet: Sheet, shapes: Sequence[_Shape], shown: set[int]) -> None:
        self._sheet = sheet
        self._shapes = shapes
        self._shown = shown
        self._width = max(map(len, shapes))
        self._has_complained = False

    def tidy(self, answer: SheetAnswer) -> SheetAnswer:
        """The same with capital letters, and without currencies that aren't where they should."""
        lists = [
            one.model_copy(update={"currencies": [*filter(self._is_there, one.currencies)]})
            for one in _in_capitals(answer).lists
        ]
        return answer.model_copy(update={"lists": lists})

    def __call__(self, answer: SheetAnswer) -> str | None:
        answer = _in_capitals(answer)
        is_list = answer.kind == "list"
        problems = list(self._problems(answer)) if is_list else []
        if is_list and not problems and not self._has_complained:
            problems = list(self._doubts(answer))
        self._has_complained = True
        if not problems:
            return None
        return "\n".join(
            [
                "This doesn't fit the sheet:",
                *(f"- {problem}" for problem in dict.fromkeys(problems)),
                "Give the whole answer again.",
            ]
        )

    def _problems(self, answer: SheetAnswer) -> Iterator[str]:
        if not answer.lists:
            yield "You named no list."
        before = 0
        for one in answer.lists:
            if not before < one.first_row <= len(self._sheet.rows):
                yield f"No list can start in row {one.first_row}."
            before = one.first_row
            yield from self._odd_columns(one)

    def _doubts(self, answer: SheetAnswer) -> Iterator[str]:
        """What is most likely a slip. If the model stays with it, it is taken as it is."""
        for one in answer.lists:
            for sign in one.currencies:
                if not self._is_there(sign):
                    yield f"“{sign.text}” does not stand in cell {sign.cell}."
        first = answer.lists[0].first_row
        invoices = _of_invoices(self._shapes, answer, self._shown)
        for row, shape in enumerate(self._shapes[: first - 1], 1):
            if shape and shape in invoices:
                yield (
                    f"Row {row} looks like the rows of the list that starts in row {first}. "
                    "If it holds an invoice, the list has to start there."
                )
                return

    def _odd_columns(self, one: ListAnswer) -> Iterator[str]:
        columns: defaultdict[str, list[str]] = defaultdict(list)
        values: defaultdict[str, list[str]] = defaultdict(list)
        for column in one.columns:
            columns[column.holds].append(column.column)
            values[column.column].append(column.holds)
            if not (column.column.isalpha() and 0 <= column_of(column.column) < self._width):
                yield f"The sheet has no column {column.column}."
        for held, letters in columns.items():
            if len(letters) > 1 and held not in _SEVERAL:
                yield (
                    f"Only one column of a list can hold the {held.replace('_', ' ')}. "
                    f"You named {' and '.join(letters)}."
                )
        for letter, held in values.items():
            if len(held) > 1:
                yield f"Column {letter} can only hold one value. You named {' and '.join(held)}."
        if not columns.keys() & {*_TELLING}:
            yield (
                "A list needs a column for the number or an amount of the invoices. "
                "If the sheet lists no invoices, it is of another kind."
            )

    def _is_there(self, sign: ListCurrency) -> bool:
        try:
            cell = self._sheet.rows[row_of(sign.cell) - 1][column_of(sign.cell)]
        except ValueError, IndexError:
            return False
        return bool(sign.text.strip()) and sign.text.strip() in cell.text
