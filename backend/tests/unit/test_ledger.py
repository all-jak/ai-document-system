"""Copying the rows of a list, once it is known what its columns hold."""

from datetime import date
from decimal import Decimal
from string import ascii_uppercase

import openpyxl
import pytest

from docintel.domain.invoice import DocumentType, FieldStatus
from docintel.domain.validation import Severity, validate
from docintel.extraction.answers import SheetAnswer
from docintel.extraction.ledger import lists_in
from docintel.pipeline.spreadsheet import read_csv, read_workbook
from tests.support.ai import column_at, list_at, sheet_answer, sign_at

SHORT = {
    "number": "invoice_number",
    "date": "invoice_date",
    "supplier": "supplier_name",
    "customer": "customer_name",
    "text": "item_description",
    "qty": "item_quantity",
    "price": "item_unit_price",
    "net": "item_net_amount",
    "gross": "item_gross_amount",
}


def columns_of(holds: str, doubts: dict[str, str] | None = None) -> list[dict]:
    """What the columns from A on hold. A dash stands for one that means nothing."""
    return [
        column_at(letter, SHORT.get(held, held), (doubts or {}).get(held))
        for letter, held in zip(ascii_uppercase, holds.split(), strict=False)
        if held != "-"
    ]


@pytest.fixture
def copied(tmp_path):
    """The invoices in a list. Rows given as text are those of a CSV file."""

    def copying(holds, *rows, doubts=None, other_rows=(), heading=None, **listed):
        heading = heading or holds.split()
        if isinstance(rows[0], str):
            lines = [";".join(heading), *rows]
            (tmp_path / "list.csv").write_text("\n".join(lines), "utf-8")
            sheet = read_csv(tmp_path / "list.csv")
        else:
            book = openpyxl.Workbook()
            for row in (heading, *rows):
                book.active.append(row)
            book.save(tmp_path / "list.xlsx")
            [sheet] = read_workbook(tmp_path / "list.xlsx")
        listing = list_at(2, *columns_of(holds, doubts), **listed)
        plan = SheetAnswer.model_validate(sheet_answer(listing, other_rows=other_rows))
        return [one.read(entry) for one in lists_in(sheet, 1, plan) for entry in one.entries]

    return copying


def problems(invoice):
    found = validate(invoice, today=date(2026, 6, 1))
    return [issue.message for issue in found if issue.severity is not Severity.INFO]


def values(field):
    return field.value, field.status


BOOKED = "number date supplier currency subtotal tax total"


# --- One row for each invoice --------------------------------------------------


def test_each_row_becomes_an_invoice_with_the_cells_it_came_from(copied):
    [invoice] = copied(BOOKED, ["INV-1", date(2026, 5, 3), "Acme Ltd", "GBP", 100, 20.5, 120.5])
    assert invoice.document_type is DocumentType.LEDGER_ENTRY
    assert invoice.invoice_number.value == "INV-1"
    assert invoice.invoice_date.value == date(2026, 5, 3)
    assert invoice.supplier_name.value == "Acme Ltd"
    assert (invoice.subtotal.value, invoice.tax.value) == (100, Decimal("20.50"))
    assert values(invoice.total) == (Decimal("120.50"), FieldStatus.FOUND)
    assert (invoice.total.evidence.cell, invoice.total.evidence.quote) == ("G2", "120.50")
    assert invoice.total.evidence.page == 1
    assert values(invoice.currency) == ("GBP", FieldStatus.FOUND)
    assert invoice.currency.confidence == 1
    assert problems(invoice) == []


def test_what_cannot_be_read_is_invalid_and_an_empty_cell_is_missing(copied):
    [invoice] = copied(BOOKED, ["INV-1", "soon", "Acme Ltd", None, 100, None, "see note"])
    assert values(invoice.invoice_date) == (None, FieldStatus.INVALID)
    assert invoice.invoice_date.evidence.quote == "soon"
    assert values(invoice.total) == (None, FieldStatus.INVALID)
    assert values(invoice.tax) == (None, FieldStatus.MISSING)
    assert (invoice.tax.evidence.cell, invoice.tax.evidence.quote) == ("F2", "")


def test_an_empty_cell_is_a_gap_and_a_column_that_is_not_there_is_none(copied):
    with_gap = copied("number date supplier subtotal total", "INV-1;2026-05-03;Acme;50.00;")
    without = copied("number date supplier subtotal", "INV-1;2026-05-03;Acme;50.00")
    assert problems(with_gap[0]) == ["No total was found."]
    assert problems(without[0]) == []


@pytest.mark.parametrize(
    "row", ["INV-2;;5000", ";Beta Ltd;5000", ";;5000", "INV-2;;", "INV-2;Beta Ltd;"]
)
def test_an_incomplete_row_is_kept(copied, row):
    rows = ("INV-1;Acme Ltd;120", row, "INV-3;Gamma Ltd;60")
    assert len(copied("number supplier total", *rows)) == 3


def test_rows_without_anything_and_those_of_another_kind_are_passed_over(copied):
    rows = ("INV-1;Acme;120", ";;", "Total;;120", ";;;checked by JD", "INV-2;Beta;60")
    found = copied("number supplier total -", *rows, other_rows=[4])
    assert [invoice.invoice_number.value for invoice in found] == ["INV-1", "INV-2"]


def test_what_a_column_may_mean_instead_is_said_with_every_value(copied):
    unsure = "Nothing says whether this includes the tax."
    [first, second] = copied(
        "number date supplier total",
        "INV-1;2026-05-03;Acme;120.00",
        "INV-2;2026-05-03;Acme;",
        doubts={"total": unsure},
    )
    assert values(first.total) == (120, FieldStatus.UNCERTAIN)
    assert (first.total.confidence, first.total.note) == (0.5, unsure)
    assert problems(first) == [unsure]
    assert problems(second) == ["No total was found."]


def test_the_only_line_of_an_invoice_may_be_described_beside_it(copied):
    [invoice] = copied(
        "number date supplier text qty price subtotal tax total",
        "INV-1;2026-05-03;Acme Ltd;Desk;2;50.00;100.00;20.00;120.00",
    )
    [line] = invoice.line_items
    assert (line.description, line.quantity, line.unit_price) == ("Desk", 2, 50)
    assert line.evidence.cell == "D2"
    assert line.evidence.quote == "Desk  2  50.00"
    assert problems(invoice) == []


def test_a_second_list_is_read_by_its_own_columns(tmp_path):
    rows = ["no,supplier,total", "INV-1,Acme,120.00", "", "no,total,supplier", "CN-1,-12.00,Beta"]
    (tmp_path / "list.csv").write_text("\n".join(rows), "utf-8")
    plan = sheet_answer(
        list_at(2, *columns_of("number supplier total")),
        list_at(5, *columns_of("number total supplier")),
        other_rows=[4],
    )
    lists = lists_in(read_csv(tmp_path / "list.csv"), 1, SheetAnswer.model_validate(plan))
    found = [one.read(entry) for one in lists for entry in one.entries]
    assert [(one.supplier_name.value, one.total.value) for one in found] == [
        ("Acme", 120),
        ("Beta", -12),
    ]


# --- Dates ---------------------------------------------------------------------


def test_the_other_dates_of_the_column_tell_day_from_month(copied):
    first, _ = copied("number date", "INV-1;03/04/2026", "INV-2;25/04/2026", order="month_first")
    assert values(first.invoice_date) == (date(2026, 4, 3), FieldStatus.FOUND)
    assert (first.invoice_date.confidence, first.invoice_date.note) == (1, None)


@pytest.mark.parametrize(
    ("order", "day", "words"),
    [
        ("day_first", date(2026, 4, 3), "3 April 2026"),
        ("month_first", date(2026, 3, 4), "4 March 2026"),
    ],
)
def test_or_else_what_the_model_says_about_the_list(copied, order, day, words):
    first, second = copied("number date", "INV-1;03/04/2026", "INV-2;05/05/2026", order=order)
    assert values(first.invoice_date) == (day, FieldStatus.FOUND)
    assert first.invoice_date.confidence == 0.85
    assert first.invoice_date.note == f"“03/04/2026” was read as {words}."
    assert second.invoice_date.confidence == 1


def test_a_date_that_nothing_settles_is_shown_to_a_person(copied):
    [invoice] = copied("number date", "INV-1;03/04/2026")
    assert invoice.invoice_date.status is FieldStatus.UNCERTAIN
    assert invoice.invoice_date.note == "Could be 3 April 2026 or 4 March 2026."


# --- Amounts and currencies ----------------------------------------------------


def test_a_german_list_is_understood(copied):
    [invoice] = copied("number date supplier total", "R-1;29.05.2026;Müller GmbH;1.234,50 €")
    assert invoice.invoice_date.value == date(2026, 5, 29)
    assert invoice.total.value == Decimal("1234.50")
    assert values(invoice.currency) == ("EUR", FieldStatus.FOUND)
    assert invoice.currency.evidence.cell == "D2"


def test_three_digits_behind_a_mark_depend_on_the_currency_of_the_row(copied):
    rows = ("A-1;BHD;77.825", "A-2;IDR;45.000", "A-3;;45.000")
    found = copied("number currency total", *rows)
    assert [invoice.total.value for invoice in found] == [Decimal("77.825"), 45000, 45000]
    [invoice] = copied("number total", "A-1;BHD 77.825")
    assert invoice.total.value == Decimal("77.825")


def test_amounts_may_carry_any_sign_of_a_currency(copied):
    first, second, third, fourth = copied(
        "number total",
        "A-1;12 700 Ft",
        "A-2;120,50 Taler",
        "A-3;see note 3",
        "A-4;Due 120,00",
        currencies=[sign_at("B3", "Taler", "EUR")],
    )
    assert values(first.total) == (Decimal(12700), FieldStatus.FOUND)
    assert values(first.currency) == ("HUF", FieldStatus.FOUND)
    assert values(second.total) == (Decimal("120.50"), FieldStatus.FOUND)
    assert values(third.total) == values(fourth.total) == (None, FieldStatus.INVALID)


def test_a_sign_with_several_meanings_is_what_the_model_says(copied):
    rows = ("INV-1;$;120.00", "INV-2;EUR;60.00", "INV-3;US$;9.00")
    found = copied("number currency total", *rows, currencies=[sign_at("B2", "$", "CAD")])
    assert [invoice.currency.value for invoice in found] == ["CAD", "EUR", "USD"]
    assert found[0].currency.note == "“$” was read as CAD."
    assert [invoice.currency.status for invoice in found] == [FieldStatus.FOUND] * 3
    [invoice] = copied("number currency total", "INV-1;$;120.00")
    assert values(invoice.currency) == (None, FieldStatus.UNCERTAIN)


def test_a_heading_gives_the_currency_of_rows_that_have_none(copied):
    in_heading = {
        "heading": ["No", "Total (GBP)", "Currency"],
        "currencies": [sign_at("B1", "GBP", "GBP"), sign_at("C3", "EUR", "EUR")],
    }
    first, second = copied(
        "number total currency", "INV-1;120.00;", "INV-2;60.00;EUR", **in_heading
    )
    assert (first.currency.value, first.currency.evidence.cell) == ("GBP", "B1")
    assert (second.currency.value, second.currency.evidence.cell) == ("EUR", "C3")


def test_the_heading_of_the_total_counts_more_than_others(copied):
    [invoice] = copied(
        "number - total",
        "INV-1;130.00;120.00",
        heading=["No", "In dollars (USD)", "Total (GBP)"],
        currencies=[sign_at("B1", "USD", "USD"), sign_at("C1", "GBP", "GBP")],
    )
    assert invoice.currency.value == "GBP"


def test_a_sign_below_the_headings_only_counts_where_it_stands(copied):
    first, second = copied(
        "number total", "INV-1;120.00 €", "INV-2;60.00", currencies=[sign_at("B2", "€", "EUR")]
    )
    assert (first.currency.value, second.currency.value) == ("EUR", None)
    assert second.currency.status is FieldStatus.MISSING


def test_taxes_and_charges_may_stand_side_by_side(copied):
    first, second = copied(
        "number date supplier subtotal tax tax tax charges total",
        "GST/1;2026-05-03;Acme;100.00;9.00;9.00;0.00;5.00;123.00",
        "GST/2;2026-05-04;Acme;200.00;;;36.00;;236.00",
    )
    assert (first.tax.value, first.tax.note) == (18, "Sum of 3 columns.")
    assert (first.tax.evidence.quote, first.tax.evidence.cell) == ("9.00 + 9.00 + 0.00", "E2")
    assert first.shipping.value == 5
    assert (second.tax.value, second.tax.note) == (36, None)
    assert problems(first) == problems(second) == []


@pytest.mark.parametrize("rate", ["20", 0.2, "20 %"])
def test_the_tax_can_be_compared_with_its_rate(copied, rate):
    found = copied(
        "number date supplier subtotal tax_rate tax total",
        ["INV-1", date(2026, 5, 3), "Acme Ltd", 100, rate, 20, 120],
        ["INV-2", date(2026, 5, 4), "Acme Ltd", 100, rate, 25, 125],
        ["INV-3", date(2026, 5, 5), "Acme Ltd", 100, None, 25, 125],
    )
    assert [[(line.rate, line.amount) for line in one.tax_lines] for one in found] == [
        [(20, 20)],
        [(20, 25)],
        [],
    ]
    assert [problems(one) for one in found] == [
        [],
        ["20% of 100.00 is 20.00, but the tax says 25.00."],
        [],
    ]


def test_rates_that_stand_side_by_side_are_added_up_like_their_taxes(copied):
    found = copied(
        "number date supplier subtotal tax_rate tax tax_rate tax tax_rate tax total",
        "GST/1;2026-05-03;Acme;100.00;9%;9.00;9%;9.00;;;118.00",
        "GST/2;2026-05-04;Acme;100.00;;;;;18%;18.00;118.00",
        "GST/3;2026-05-05;Acme;100.00;9%;9.00;9%;16.00;;;125.00",
        "GST/4;2026-05-06;Acme;100.00;9%;9.00;as usual;9.00;;;118.00",
    )
    assert [[(line.rate, line.amount) for line in one.tax_lines] for one in found] == [
        [(18, 18)],
        [(18, 18)],
        [(18, 25)],
        [],
    ]
    assert [problems(one) for one in found] == [
        [],
        [],
        ["18% of 100.00 is 18.00, but the tax says 25.00."],
        [],
    ]


def test_a_discount_in_percent_is_worked_out_if_it_leads_to_the_total(copied):
    rows = ("100.00;10;18.00;108.00", "90.00;10%;18.00;108.00", "100.00;10;18.00;109.00")
    before, after, neither = copied(
        "number date supplier subtotal discount_rate tax total",
        *(f"INV-{number};2026-05-03;Acme;{row}" for number, row in enumerate(rows)),
    )
    assert (before.discount.value, before.discount.note) == (10, "10% of 100.00.")
    assert before.discount.evidence.cell == "E2"
    assert (after.discount.value, neither.discount.value) == (None, None)
    assert problems(before) == problems(after) == []
    assert problems(neither) == ["Subtotal plus tax is 118.00, but the total says 109.00."]


def test_a_discount_is_an_amount_with_or_without_a_minus(copied):
    found = copied("number subtotal discount total", "1;100;10;90", "2;100;-10;90")
    assert [invoice.discount.value for invoice in found] == [10, 10]


# --- A row for each line item --------------------------------------------------

ITEMS = "number date supplier text qty price"
DESK = "INV-1;2026-05-03;Acme Ltd;Desk;2;50.00"
LAMP = "INV-1;2026-05-03;Acme Ltd;Lamp;1;20.00"


@pytest.fixture
def itemised(copied):
    def copying(holds, *rows, **listed):
        return copied(holds, *rows, of="line_item", **listed)

    return copying


def test_rows_with_the_same_number_are_the_lines_of_one_invoice(itemised):
    [invoice] = itemised(f"{ITEMS} net total", f"{DESK};100.00;120.00", f"{LAMP};20.00;120.00")
    assert [(item.description, item.amount) for item in invoice.line_items] == [
        ("Desk", 100),
        ("Lamp", 20),
    ]
    assert (invoice.total.value, invoice.total.evidence.cell) == (120, "H2")
    assert problems(invoice) == []


def test_the_lines_of_an_invoice_need_not_stand_together(itemised):
    first, second = itemised(
        "number supplier text gross",
        "A-1;Acme;Paper;10.00",
        "A-2;Acme;Ink;9.00",
        "A-1;Acme;Pens;6.00",
        "A-2;;Glue;1.00",
    )
    assert [item.description for item in first.line_items] == ["Paper", "Pens"]
    assert [item.description for item in second.line_items] == ["Ink", "Glue"]
    assert (first.total.value, second.total.value) == (16, 10)


def test_the_same_number_from_another_supplier_is_another_invoice(itemised):
    found = itemised("number supplier text gross", "1;Acme;Paper;10.00", "1;Beta;Pens;6.00")
    assert [invoice.supplier_name.value for invoice in found] == ["Acme", "Beta"]


def test_a_number_that_is_only_given_once_holds_for_the_rows_below(itemised):
    first, second, third = itemised(
        "number supplier text gross total",
        "A-1;Acme;Paper;10.00;",
        ";;Pens;6.00;16.00",
        ";Acme;Glue;1.00;",
        "A-2;Acme;Ink;9.00;9.00",
        ";Beta;Desk;80.00;80.00",
    )
    assert [item.description for item in first.line_items] == ["Paper", "Pens", "Glue"]
    assert (first.total.value, first.total.evidence.cell) == (16, "E3")
    assert len(second.line_items) == len(third.line_items) == 1
    assert values(third.invoice_number) == (None, FieldStatus.MISSING)


def test_an_invoice_comes_to_the_sum_of_its_rows(itemised):
    [invoice] = itemised(
        f"{ITEMS} net item_tax gross",
        f"{DESK};100.00;20.00;120.00",
        f"{LAMP};20.00;4.00;24.00",
    )
    amounts = (invoice.subtotal.value, invoice.tax.value, invoice.total.value)
    assert amounts == (120, 24, 144)
    assert invoice.total.note == "Sum of 2 rows."
    assert (invoice.total.evidence.quote, invoice.total.evidence.cell) == ("120.00 + 24.00", "I2")
    assert [(item.tax, item.amount) for item in invoice.line_items] == [(20, 100), (4, 20)]
    assert problems(invoice) == []


def test_a_sum_is_not_made_up_from_the_rows_that_can_be_read(itemised):
    def lamp(amounts):
        [invoice] = itemised(
            f"{ITEMS} net item_tax gross", f"{DESK};100.00;20.00;120.00", f"{LAMP};{amounts}"
        )
        return invoice

    unread = lamp("20.00;4.00;see note")
    assert values(unread.total) == (None, FieldStatus.INVALID)
    assert (unread.total.evidence.quote, unread.total.evidence.cell) == ("see note", "I3")
    empty = lamp("20.00;4.00;")
    assert values(empty.total) == (None, FieldStatus.MISSING)
    assert empty.total.evidence.cell == "I3"
    assert "No total was found." in problems(empty)
    untaxed = lamp("20.00;;20.00")
    assert (untaxed.tax.value, untaxed.total.value) == (20, 140)


@pytest.mark.parametrize(
    ("holds", "desk", "lamp", "amounts"),
    [
        ("net total", "100.00;120.00", "20.00;120.00", (120, None, 120)),
        ("item_discount net total", "10;90.00;110.00", ";20.00;110.00", (110, None, 110)),
        ("item_discount_rate net total", "10%;90.00;109.00", "5%;19.00;109.00", (109, None, 109)),
        ("item_tax_rate net total", "20;100.00;144.00", "20;20.00;144.00", (120, None, 144)),
        ("item_tax_rate gross total", "20;120.00;144.00", "20;24.00;144.00", (None, None, 144)),
        ("item_tax gross total", "20.00;120.00;144.00", "4.00;24.00;144.00", (None, 24, 144)),
        ("net item_tax total", "100.00;20.00;144.00", "20.00;4.00;144.00", (120, 24, 144)),
        ("net item_tax", "100.00;20.00", "20.00;4.00", (120, 24, None)),
        ("item_tax_rate net", "20;100.00", "20;20.00", (120, None, None)),
        ("item_tax_rate gross", "20;120.00", "20;24.00", (None, None, 144)),
        ("net gross", "100.00;120.00", "20.00;24.00", (120, None, 144)),
        ("net subtotal tax", "100.00;120.00;24.00", "20.00;120.00;24.00", (120, 24, None)),
        ("gross", "100.00", "20.00", (None, None, 120)),
        ("total", "120.00", "120.00", (None, None, 120)),
        (
            "net subtotal discount charges tax total",
            "100.00;120.00;10.00;5.00;23.00;138.00",
            "20.00;120.00;10.00;5.00;23.00;138.00",
            (120, 23, 138),
        ),
        (
            "net item_tax_rate item_tax item_tax gross",
            "100.00;18%;9.00;9.00;118.00",
            "20.00;18%;1.80;1.80;23.60",
            (120, Decimal("21.60"), Decimal("141.60")),
        ),
    ],
)
def test_correct_lists_of_items_raise_no_alarm(itemised, holds, desk, lamp, amounts):
    [invoice] = itemised(f"{ITEMS} {holds}", f"{DESK};{desk}", f"{LAMP};{lamp}")
    assert problems(invoice) == []
    assert (invoice.subtotal.value, invoice.tax.value, invoice.total.value) == amounts
    assert [item.description for item in invoice.line_items] == ["Desk", "Lamp"]


def test_a_total_that_differs_within_an_invoice_is_reported(itemised):
    [invoice] = itemised(f"{ITEMS} net total", f"{DESK};100.00;120.00", f"{LAMP};20.00;121.00")
    assert invoice.total.value == 120
    assert problems(invoice) == [
        "Cell H3 states another total (121.00). Please check which one is right."
    ]


def test_a_line_that_does_not_come_to_its_amount_is_noticed(itemised):
    [invoice] = itemised(f"{ITEMS} net", f"{DESK};90.00")
    assert problems(invoice) == ["Line 1: 2 × 50.00 is 100.00, but the line says 90.00."]


def test_a_discount_is_taken_off_the_line_it_stands_in(itemised):
    [invoice] = itemised(f"{ITEMS} item_discount net", f"{DESK};-10.00;90.00", f"{LAMP};2.00;18.00")
    assert [item.discount for item in invoice.line_items] == [10, 2]
    assert invoice.discount.status is FieldStatus.MISSING
    assert problems(invoice) == []


def test_a_number_in_a_line_that_cannot_be_read_is_marked(itemised):
    [invoice] = itemised(
        "number supplier text qty price item_tax_rate net",
        ["INV-1", "Acme", "Desk", 1, 95, 20, 95],
        ["INV-1", "Acme", "Lamp", "two", 10, 2096, 20],
        ["INV-1", "Acme", "Paper", "3 pcs", 2, 20, 6],
    )
    first, second, third = invoice.line_items
    assert (first.tax_rate, first.status) == (20, {})
    assert (second.quantity, second.tax_rate, second.amount) == (None, None, 20)
    assert second.status == {"quantity": FieldStatus.INVALID, "tax_rate": FieldStatus.INVALID}
    assert third.quantity == 3


@pytest.mark.parametrize(
    ("stored", "rates"),
    [
        ([0.2, 0.05, 0], [20, 5, 0]),
        (["20%", "5%", "0%"], [20, 5, 0]),
        ([20, 0.5, 0], [20, Decimal("0.5"), 0]),
    ],
)
def test_a_workbook_stores_percentages_as_shares(itemised, stored, rates):
    rows = [["INV-1", "Desk", rate, 95] for rate in stored]
    [invoice] = itemised("number text item_tax_rate net", *rows)
    assert [item.tax_rate for item in invoice.line_items] == rates


def test_a_doubt_about_a_column_of_the_lines_is_said_with_each_of_them(itemised):
    unsure = "This may be the price of one piece."
    [invoice] = itemised(f"{ITEMS} net", f"{DESK};100.00", f"{LAMP};20.00", doubts={"net": unsure})
    assert [(item.status, item.note) for item in invoice.line_items] == [
        ({"amount": FieldStatus.UNCERTAIN}, unsure)
    ] * 2
    assert values(invoice.subtotal) == (120, FieldStatus.UNCERTAIN)
    assert invoice.subtotal.note == unsure
    assert f"Lines 1 and 2: {unsure}" in problems(invoice)


def test_a_line_far_down_the_sheet_is_found_on_its_own_page(itemised):
    [invoice] = itemised(f"{ITEMS} gross", *[f"{LAMP};20.00"] * 250)
    assert [invoice.line_items[at].evidence.page for at in (0, 198, 199, 249)] == [1, 1, 2, 2]
    assert invoice.total.value == 5000
    assert invoice.total.evidence.quote == "20.00 + 20.00 + 20.00 + …"
