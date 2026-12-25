import csv
import io
from datetime import date
from decimal import Decimal

import pytest

from docintel.services.tabular import csv_lines


def read(rows, columns=("Text", "Amount")):
    data = b"".join(csv_lines(columns, rows))
    assert data.startswith(b"\xef\xbb\xbf"), "Excel needs the mark to read UTF-8"
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))


def test_values_are_written_as_people_expect_them():
    rows = read([('Krüger, "KG"', Decimal("-1234.5000")), (None, date(2026, 3, 1))])
    assert rows == [["Text", "Amount"], ['Krüger, "KG"', "-1234.50"], ["", "2026-03-01"]]


@pytest.mark.parametrize("text", ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1", "=HYPERLINK(1)"])
def test_text_from_a_document_never_becomes_a_formula(text):
    [_, [cell, _]] = read([(text, None)])
    assert cell == "'" + text


def test_ordinary_text_is_left_alone():
    [_, [cell, _]] = read([("A-1 = B", None)])
    assert cell == "A-1 = B"
