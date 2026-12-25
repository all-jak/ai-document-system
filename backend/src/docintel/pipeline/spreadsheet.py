"""Reading workbooks and CSV files.

A sheet is kept as rows of typed cells, for lists that are copied row by row. It is also shown
as pages: cells become words with an address, so that an invoice laid out in a sheet can be
read like a printed one.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from string import ascii_uppercase, digits

from charset_normalizer import from_bytes
from python_calamine import CalamineError, CalamineWorkbook, PasswordError

from docintel.domain.amounts import TOO_LARGE
from docintel.pipeline.errors import DocumentError
from docintel.pipeline.layout import Page, PageSource, Word

ROWS_PER_PAGE = 200
MAX_CELLS = 2_000_000
"""In all sheets together. A filled cell takes up to 300 bytes of memory."""
MAX_VALUE = 1_000_000
SAMPLE_ROWS = 30
_UNSTORABLE = re.compile("[\x00-\x08\x0e-\x1f\ud800-\udfff]")
"""Control characters and half surrogate pairs, which no database accepts as text."""

type CellValue = str | Decimal | date | None


@dataclass(frozen=True, slots=True)
class Cell:
    value: CellValue
    text: str
    address: str


_EMPTY = Cell(None, "", "")
"""One for all of them, because sheets can be nearly empty and very large."""


@dataclass(frozen=True)
class Sheet:
    name: str | None
    """A CSV file has none."""
    rows: list[list[Cell]]


def address_of(row: int, column: int) -> str:
    letters = ""
    column += 1
    while column:
        column, remainder = divmod(column - 1, 26)
        letters = chr(65 + remainder) + letters
    return f"{letters}{row + 1}"


def row_of(address: str) -> int:
    """Counted from 1, as spreadsheets do."""
    return int(address.lstrip(ascii_uppercase))


def column_of(address: str) -> int:
    """Counted from 0. The letters alone will do."""
    number = 0
    for letter in address.rstrip(digits):
        number = number * 26 + ord(letter) - 64
    return number - 1


def _cell(raw: object, row: int, column: int) -> Cell:
    if raw is None or raw == "":
        return _EMPTY
    address = address_of(row, column)
    match raw:
        case bool():
            return Cell(str(raw).upper(), str(raw).upper(), address)
        case int() | float() if abs(raw) < float(TOO_LARGE):  # not true for NaN either
            number = Decimal(f"{raw:.6f}")
            whole = number == number.to_integral_value()
            shown = f"{number:.0f}" if whole else f"{number.normalize():f}"
            if not whole and len(shown.partition(".")[2]) < 2:
                shown = f"{number:.2f}"
            return Cell(Decimal(shown), shown, address)
        case int() | float() if raw == raw // 1 and abs(raw) < 1e20:  # a reference
            return Cell(f"{raw:.0f}", f"{raw:.0f}", address)
        case datetime():
            return Cell(raw.date(), raw.date().isoformat(), address)
        case date():
            return Cell(raw, raw.isoformat(), address)
        case time() | timedelta():
            return Cell(str(raw), str(raw), address)
        case _:
            text = " ".join(_UNSTORABLE.sub("", str(raw)).split())
            return Cell(text or None, text, address)


def _check_size(cells: int) -> None:
    if cells > MAX_CELLS:
        raise DocumentError(
            "too_many_rows",
            f"The file has more than {MAX_CELLS:,} cells, which is the most we accept.",
        )


def _sheet(name: str | None, raw_rows: Sequence[Sequence[object]]) -> Sheet:
    rows = [
        [_cell(raw, row, column) for column, raw in enumerate(raw_row)]
        for row, raw_row in enumerate(raw_rows)
    ]
    while rows and not any(cell.text for cell in rows[-1]):
        rows.pop()
    return Sheet(name, rows)


_PLACE = re.compile(rb"""\sr\s*=\s*["']([A-Z]{1,3})(\d{1,7})["']""")


_DAMAGED = (OSError, ValueError, RuntimeError, zipfile.BadZipFile, zlib.error)
"""What Python says about archives that are broken, encrypted or packed in an unknown way."""


def _count_cells(path: Path) -> int:
    """How many cells the sheets of an XLSX file reach across, empty ones included.

    To read a sheet, room is made for all of them. A file of five kilobytes with something
    in its first and its last cell would take all the memory there is.
    """
    cells = 0
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if not name.startswith("xl/worksheets/") or not name.endswith(".xml"):
                continue
            columns, rows, rest = {b"A"}, {0}, b""
            with archive.open(name) as sheet:
                while chunk := sheet.read(1 << 20):
                    places = _PLACE.findall(rest + chunk)
                    columns |= {column for column, _ in places}
                    rows = {max(rows | set(map(int, {row for _, row in places})))}
                    rest = chunk[-32:]
            last = max(columns, key=lambda column: (len(column), column))
            cells += max(rows) * (column_of(last.decode()) + 1)
    return cells


def read_workbook(path: Path) -> list[Sheet]:
    """Every sheet that has content, in workbook order. Reads XLSX and XLS."""
    try:
        if zipfile.is_zipfile(path):
            _check_size(_count_cells(path))
        workbook = CalamineWorkbook.from_path(str(path))
        sheets, cells = [], 0
        for name in workbook.sheet_names:
            raw = workbook.get_sheet_by_name(name)
            last_row, last_column = raw.end or (-1, -1)
            cells += (last_row + 1) * (last_column + 1)
            _check_size(cells)
            sheets.append(_sheet(name, raw.to_python(skip_empty_area=False)))
    except PasswordError as error:
        raise DocumentError(
            "password_protected",
            "The workbook is password-protected. Upload a copy without a password.",
        ) from error
    except (CalamineError, *_DAMAGED) as error:
        raise DocumentError(
            "corrupt_file", "The workbook is damaged and can't be opened."
        ) from error
    filled = [sheet for sheet in sheets if sheet.rows]
    if not filled:
        raise DocumentError("no_content", "The workbook has no data in it.")
    return filled


def read_csv(path: Path) -> Sheet:
    """Read a CSV file, working out its encoding and delimiter."""
    text = io.StringIO(_decode(path.read_bytes()), newline=None).read()
    lines = [line for line in text.split("\n") if line.strip()]
    if not lines:
        raise DocumentError("no_content", "The file has no data in it.")
    csv.field_size_limit(MAX_VALUE)
    try:
        widths = {mark: _usual_width(lines[:SAMPLE_ROWS], mark) for mark in ",;\t|"}
        delimiter = max(widths, key=lambda mark: _regularity(*widths[mark]))
        rows = _split(text, delimiter, widths[delimiter][0])
    except csv.Error as error:
        raise DocumentError("corrupt_file", "The CSV file is damaged and can't be read.") from error
    _check_size(sum(map(len, rows)))
    return _sheet(None, rows)


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        best = from_bytes(data, cp_isolation=["cp1252", "cp1250", "cp1251", "shift_jis"]).best()
        return str(best) if best else data.decode("cp1252", errors="replace")


def _usual_width(lines: list[str], delimiter: str) -> tuple[int, float]:
    """How many values most lines have, and the share of those that do."""
    counts = [len(_split_line(line, delimiter)) for line in lines]
    usual = max(set(counts), key=counts.count)
    return usual, counts.count(usual) / len(counts)


def _regularity(width: int, share: float) -> float:
    """Prefer the delimiter that splits every line into the same number of parts."""
    return 0.0 if width == 1 else share * min(width, 20)


def _split(text: str, delimiter: str, width: int) -> list[list[str]]:
    """The rows of a file.

    A quotation mark that is never closed takes everything up to the next one for a single
    value. That would be many rows, and nobody would miss them.
    """
    try:
        return list(csv.reader(io.StringIO(text), delimiter=delimiter, strict=True))
    except csv.Error:
        rows = _loosely(text, delimiter)
    if rows and not any(_holds_rows(value, delimiter, width) for row in rows for value in row):
        return rows
    return [_split_line(line, delimiter) for line in text.split("\n")]


def _loosely(text: str, delimiter: str) -> list[list[str]]:
    try:
        return list(csv.reader(io.StringIO(text), delimiter=delimiter))
    except csv.Error:  # a value that is far too long, perhaps because it holds other rows
        return []


def _holds_rows(value: str, delimiter: str, width: int) -> bool:
    _, *more = value.split("\n")
    return any(line.count(delimiter) >= width - 1 for line in more)


def _split_line(line: str, delimiter: str) -> list[str]:
    """A single line. If a quotation mark is not closed in it, it belongs to the text."""
    row, *next_line = csv.reader([f"{line}\n", "x"], delimiter=delimiter)
    if next_line:
        return row
    opening = line.rfind(f'{delimiter}"')
    before = next(csv.reader([line[:opening]], delimiter=delimiter), []) or [""]
    after = csv.reader([line[opening + 1 :]], delimiter=delimiter, quoting=csv.QUOTE_NONE)
    return [*(before if opening >= 0 else []), *next(after)]


# --- Sheets shown as pages ---------------------------------------------------


def page_of(first_page: int, row: int) -> int:
    """The page that shows a row, counted from 1, of the sheet that starts on ``first_page``."""
    return first_page + (row - 1) // ROWS_PER_PAGE


def sheet_pages(sheet: Sheet, first_number: int) -> list[Page]:
    """The sheet as pages of words laid out on its own grid."""
    columns = max(
        (column for row in sheet.rows for column, cell in enumerate(row, 1) if cell.text), default=1
    )
    pages = []
    for start in range(0, len(sheet.rows), ROWS_PER_PAGE):
        chunk = sheet.rows[start : start + ROWS_PER_PAGE]
        words = [
            Word(
                text=cell.text,
                x0=column / columns,
                y0=(row + 0.1) / len(chunk),
                x1=(column + 0.9) / columns,
                y1=(row + 0.9) / len(chunk),
                cell=cell.address,
            )
            for row, cells in enumerate(chunk)
            for column, cell in enumerate(cells)
            if cell.text
        ]
        pages.append(
            Page(
                number=first_number + len(pages),
                width=columns * 100,
                height=len(chunk) * 20,
                source=PageSource.SHEET,
                words=words,
                label=sheet.name,
                first_row=start + 1,
                last_row=start + len(chunk),
            )
        )
    return pages
