import csv

import openpyxl
import pytest
import xlwt
from evaluation.synthetic import make_spec, write_form

from docintel.pipeline import spreadsheet
from docintel.pipeline.errors import DocumentError
from docintel.pipeline.spreadsheet import (
    _cell,
    read_csv,
    read_workbook,
    sheet_pages,
)


def test_an_invoice_shaped_sheet_is_read_as_a_page_with_cell_addresses(tmp_path):
    spec = make_spec(1, "classic")
    target = tmp_path / "form.xlsx"
    write_form(spec, target)
    sheet = read_workbook(target)[0]
    page = sheet_pages(sheet, first_number=1)[0]
    number = next(word for word in page.words if word.text == spec.number)
    assert number.cell == "E3"
    assert "Invoice number" in page.text


def test_long_sheets_are_split_into_pages(tmp_path):
    book = openpyxl.Workbook()
    for row in range(450):
        book.active.append([f"row {row}", row])
    target = tmp_path / "long.xlsx"
    book.save(target)
    pages = sheet_pages(read_workbook(target)[0], first_number=3)
    assert [page.number for page in pages] == [3, 4, 5]
    assert [(page.first_row, page.last_row) for page in pages] == [(1, 200), (201, 400), (401, 450)]


def test_blank_cells_far_to_the_right_take_no_room_on_the_page(tmp_path):
    book = openpyxl.Workbook()
    book.active.append(["Invoice number", "INV-1"])
    book.active.cell(1, 300).value = " "
    book.active.cell(2, 200).value = " "
    target = tmp_path / "blank.xlsx"
    book.save(target)
    [page] = sheet_pages(read_workbook(target)[0], first_number=1)
    assert page.words[1].x0 == 0.5


def test_an_error_cell_is_kept_as_printed(tmp_path):
    target = tmp_path / "bad.csv"
    target.write_text("Invoice No,Vendor,Total\nA-1,Acme,#REF!\n", encoding="utf-8")
    assert read_csv(target).rows[1][2].text == "#REF!"


def texts(path):
    return [[cell.text for cell in row] for row in read_csv(path).rows]


@pytest.fixture
def ledger(tmp_path):
    """A CSV file with two hundred invoices, some of its lines replaced."""

    def write(replaced):
        lines = ["Invoice No,Supplier,Note,Total"]
        lines += [f"INV-{number},Acme Ltd,,{number}.00" for number in range(1, 201)]
        for number, line in replaced.items():
            lines[number] = line
        (tmp_path / "ledger.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return tmp_path / "ledger.csv"

    return write


@pytest.mark.parametrize(
    ("line", "cells"),
    [
        ('INV-3,Acme Ltd,"urgent,3.00', ["INV-3", "Acme Ltd", '"urgent', "3.00"]),
        ('INV-3,"Acme, Inc.","urgent,3.00', ["INV-3", "Acme, Inc.", '"urgent', "3.00"]),
        ('INV-3,,"urgent,3.00', ["INV-3", "", '"urgent', "3.00"]),
        ('"INV-3,Acme Ltd,,3.00', ['"INV-3', "Acme Ltd", "", "3.00"]),
    ],
)
@pytest.mark.parametrize("later", [{}, {50: 'INV-50,"Beta, Inc.",,50.00'}])
def test_a_quotation_mark_that_is_never_closed_does_not_hide_the_rows_below(
    ledger, line, cells, later
):
    rows = texts(ledger({3: line} | later))
    assert len(rows) == 201
    assert rows[3] == cells
    assert rows[50][1] == ("Beta, Inc." if later else "Acme Ltd")


def test_quotation_marks_inside_a_value_are_harmless(ledger):
    rows = texts(ledger({3: 'INV-3,"Acme" Ltd,5" pipe,3.00'}))
    assert rows[3] == ["INV-3", "Acme Ltd", '5" pipe', "3.00"]
    assert len(rows) == 201


def test_a_value_may_have_several_lines(ledger):
    rows = texts(ledger({3: 'INV-3,"Acme Ltd\n1 High Street, Leeds, West Yorkshire",,3.00'}))
    assert rows[3] == ["INV-3", "Acme Ltd 1 High Street, Leeds, West Yorkshire", "", "3.00"]
    assert len(rows) == 201


@pytest.mark.parametrize("end", ["\r", "\r\n", "\n"])
def test_lines_end_in_the_way_of_any_system(tmp_path, end):
    target = tmp_path / "export.csv"
    target.write_bytes(f"Invoice No,Total{end}INV-1,120{end}".encode())
    assert texts(target) == [["Invoice No", "Total"], ["INV-1", "120"]]


def test_a_long_remark_is_read_in_a_fresh_process_too(ledger, monkeypatch):
    target = ledger({3: f"INV-3,Acme Ltd,{'x' * 200_000},3.00"})
    usual = csv.field_size_limit(131_072)
    try:
        assert len(texts(target)[3][2]) == 200_000
    finally:
        csv.field_size_limit(usual)


@pytest.fixture
def far_apart(tmp_path):
    """Workbooks with very little in them, and very far away."""

    def write(name):
        if name.endswith(".xls"):
            book = xlwt.Workbook()
            for sheet in ("First", "Second", "Third"):
                book.add_sheet(sheet).write(4999, 199, "far away")
        else:
            book = openpyxl.Workbook()
            for sheet in (book.active, book.create_sheet("Second"), book.create_sheet("Third")):
                sheet.cell(5000, 200, "far away")
        book.save(tmp_path / name)
        return tmp_path / name

    return write


@pytest.mark.parametrize("name", ["sparse.xlsx", "sparse.xls"])
def test_all_sheets_together_may_not_have_too_many_cells(far_apart, name):
    with pytest.raises(DocumentError) as caught:
        read_workbook(far_apart(name))
    assert caught.value.code == "too_many_rows"
    assert caught.value.message == (
        "The file has more than 2,000,000 cells, which is the most we accept."
    )


def test_the_size_is_known_before_there_is_room_made_for_the_cells(far_apart, monkeypatch):
    target = far_apart("sparse.xlsx")
    monkeypatch.setattr(spreadsheet, "CalamineWorkbook", None)
    with pytest.raises(DocumentError, match="2,000,000 cells"):
        read_workbook(target)


@pytest.mark.parametrize("name", ["broken.xlsx", "broken.xls"])
def test_a_damaged_workbook_says_so(tmp_path, name):
    target = tmp_path / name
    head = b"PK\x03\x04" if name.endswith("x") else b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    target.write_bytes(head + b"nonsense" * 20)
    with pytest.raises(DocumentError) as caught:
        read_workbook(target)
    assert caught.value.code == "corrupt_file"


def test_a_workbook_with_a_damaged_sheet_says_so(tmp_path):
    book = openpyxl.Workbook()
    for row in range(500):
        book.active.append([f"INV-{row}", row * 1.25])
    target = tmp_path / "ledger.xlsx"
    book.save(target)
    data = bytearray(target.read_bytes())
    start = data.index(b"xl/worksheets/sheet1.xml")
    data[start + 200 : start + 260] = bytes(60)
    target.write_bytes(data)
    with pytest.raises(DocumentError) as caught:
        read_workbook(target)
    assert caught.value.code == "corrupt_file"


def test_an_empty_csv_says_so(tmp_path):
    target = tmp_path / "empty.csv"
    target.write_text("\n\n", encoding="utf-8")
    with pytest.raises(DocumentError) as caught:
        read_csv(target)
    assert caught.value.code == "no_content"


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 1e300])
def test_a_number_that_is_not_an_amount_is_kept_as_text(value):
    cell = _cell(value, 0, 0)
    assert isinstance(cell.value, str)
    assert len(cell.text) < 30


def test_characters_a_database_refuses_are_removed():
    assert _cell("A\x00B\ud800 C", 0, 0).text == "AB C"


@pytest.mark.parametrize(
    ("raw", "text"),
    [
        (20260513000123.0, "20260513000123"),
        (4915112345678, "4915112345678"),
        (2.026051300012346e16, "20260513000123460"),
    ],
)
def test_a_number_too_long_for_an_amount_keeps_its_digits(raw, text):
    assert (_cell(raw, 0, 0).text, _cell(raw, 0, 0).value) == (text, text)
