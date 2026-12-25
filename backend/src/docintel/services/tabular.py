"""Tables as CSV files that open correctly in Excel."""

from __future__ import annotations

import codecs
import csv
import io
from collections.abc import Iterable, Iterator, Sequence
from datetime import date
from decimal import Decimal
from itertools import batched

from docintel.domain.validation import plain_amount

type Cell = str | int | Decimal | date | None

_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def csv_lines(columns: Sequence[str], rows: Iterable[Sequence[Cell]]) -> Iterator[bytes]:
    """The file in parts, so that a long table never has to be in memory at once."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(columns)
    yield codecs.BOM_UTF8 + buffer.getvalue().encode()
    for some in batched(rows, 500):
        buffer.seek(0)
        buffer.truncate()
        writer.writerows([_cell(value) for value in row] for row in some)
        yield buffer.getvalue().encode()


def _cell(value: Cell) -> str | int:
    match value:
        case None:
            return ""
        case Decimal():
            return plain_amount(value)
        case date():
            return value.isoformat()
        case str() if value.startswith(_FORMULA):
            # Text from a document must not run as a formula on someone's computer.
            return f"'{value}"
        case _:
            return value
