"""Understanding a sheet: the AI model says what the columns of a list hold."""

from datetime import date

import openpyxl
import pytest

from docintel.extraction.errors import AiError
from docintel.extraction.sheets import PLAN, read_plan
from docintel.pipeline.spreadsheet import read_workbook
from tests.support.ai import *  # noqa: F403
from tests.support.ai import StandIn, column_at, list_at, sheet_answer, sign_at


def sheet_of(tmp_path, *rows, name="Ledger"):
    book = openpyxl.Workbook()
    book.active.title = name
    for row in rows:
        book.active.append(row)
    book.save(tmp_path / "book.xlsx")
    [sheet] = read_workbook(tmp_path / "book.xlsx")
    return sheet


@pytest.fixture
def plan(make_assistant):
    """What becomes of these answers, the last one of which is given for good."""

    def planning(sheet, *answers):
        given = list(answers)
        model = StandIn(lambda _: given.pop(0) if len(given) > 1 else given[0])
        return read_plan(make_assistant(model), sheet), model.asked

    return planning


HEAD = ["Invoice No", "Date", "Total"]
LISTED = list_at(2, A="invoice_number", B="invoice_date", C="total")


def long_list(tmp_path):
    """1,200 rows, with a sum below every hundred invoices and a remark somewhere."""
    rows = [HEAD]
    for number in range(1, 1200):
        if number % 101 == 0:
            rows.append(["Total", None, 100])
        elif number == 700:
            rows.append(["checked by JD"])
        else:
            rows.append([f"INV-{number}", date(2026, 5, 3), 1.25])
    return sheet_of(tmp_path, *rows)


def shown_rows(question) -> list[int]:
    lines = [line.partition(": ")[0] for line in question.text.splitlines()]
    return [int(number) for number in lines if number.isdigit()]


def test_the_model_sees_every_row_with_its_number_and_the_letters_of_its_columns(tmp_path, plan):
    sheet = sheet_of(
        tmp_path,
        ["May 2026"],
        [],
        HEAD,
        ["INV-1", date(2026, 5, 3), 120.5],
        ["INV-2", None, "9,00 €"],
    )
    answer = sheet_answer(list_at(4, A="invoice_number", B="invoice_date", C="total"))
    found, [question] = plan(sheet, answer)

    assert found.model_dump() == answer
    assert question.instructions == PLAN.instructions
    assert question.text == (
        "Sheet “Ledger” with 5 rows and the columns A to C:\n"
        "1: A=May 2026\n"
        "3: A=Invoice No | B=Date | C=Total\n"
        "4: A=INV-1 | B=2026-05-03 | C=120.50\n"
        "5: A=INV-2 | C=9,00 €"
    )


def test_a_long_sheet_is_shown_by_examples_of_every_kind_of_row(tmp_path, plan):
    _, [question] = plan(long_list(tmp_path), sheet_answer(LISTED))

    shown = shown_rows(question)
    assert shown[:30] == [*range(1, 31)]
    assert shown[-5:] == [*range(1196, 1201)]
    assert {102, 701} <= {*shown}
    assert len(shown) < 60
    assert question.text.count("\n…\n") >= 3


def test_every_row_of_a_rare_kind_is_shown(tmp_path, plan):
    sheet = long_list(tmp_path)
    _, [question] = plan(sheet, sheet_answer(LISTED))
    odd = [row for row in range(1, 1201) if not sheet.rows[row - 1][0].text.startswith("INV")]
    assert len(odd) == 13
    assert {*odd} <= {*shown_rows(question)}


def often_summed(tmp_path, *labels):
    """A list of 900 rows, every third of which is a sum with the next one of these labels."""
    rows = [HEAD]
    for number in range(300):
        rows += [[f"INV-{number}", date(2026, 5, 3), 1.25], [f"INV-9{number}", None, 2.5]]
        rows.append([labels[number % len(labels)], None, 100])
    return sheet_of(tmp_path, *rows), list(range(4, 902, 3))


def left_out(sheet, sums, plan):
    """The rows without an invoice, if the model names all the sums that it sees."""
    _, [question, *_] = plan(sheet, sheet_answer(LISTED))
    seen = [row for row in shown_rows(question) if row in sums]
    assert 3 <= len(seen) < 50
    found, asked = plan(sheet, sheet_answer(LISTED, other_rows=seen))
    assert len(asked) == 1
    return found.other_rows, seen


@pytest.mark.parametrize("labels", [["Total"], ["Total May", "Total June"], ["A Ltd sum", "B sum"]])
def test_rows_like_those_that_hold_no_invoice_are_left_out_unseen(tmp_path, plan, labels):
    sheet, sums = often_summed(tmp_path, *labels)
    assert left_out(sheet, sums, plan)[0] == sums


def test_rows_of_numbers_alone_are_left_out_like_those_that_were_seen(tmp_path, plan):
    sheet, sums = often_summed(tmp_path, None)
    assert left_out(sheet, sums, plan)[0] == sums


def test_a_heading_that_is_printed_again_and_again_is_known_by_the_ones_shown(tmp_path, plan):
    rows = [[f"INV-{number}", None, 1] for number in range(900)]
    for at in range(0, 1080, 6):
        rows.insert(at, HEAD)
    sheet = sheet_of(tmp_path, *rows)
    headings = list(range(7, 1081, 6))
    assert left_out(sheet, headings, plan)[0] == headings


def test_a_row_that_says_something_else_than_the_sums_is_kept(tmp_path, plan):
    """Such as an invoice whose number is missing, with the supplier in the wrong column."""
    sheet, sums = often_summed(tmp_path, *["Total"] * 100, "Northwind")
    rows, seen = left_out(sheet, sums, plan)
    odd = [row for row in sums if sheet.rows[row - 1][0].text == "Northwind"]
    assert len(odd) == 2
    assert not {*odd} & {*seen}
    assert rows == [row for row in sums if row not in odd]


def test_rows_of_a_kind_that_may_be_invoices_are_only_left_out_by_name(tmp_path, plan):
    sheet, _ = often_summed(tmp_path, "Total")
    found, _ = plan(sheet, sheet_answer(LISTED, other_rows=[4, 7]))
    assert found.other_rows == [4, 7]


def test_an_invoice_above_the_first_row_of_a_list_is_asked_about_once(tmp_path, plan):
    rows = [HEAD, *([f"INV-{number}", None, 1] for number in range(5))]
    late = sheet_answer(list_at(3, A="invoice_number", C="total"))
    in_time = sheet_answer(list_at(2, A="invoice_number", C="total"))

    found, asked = plan(sheet_of(tmp_path, *rows), late, in_time)
    assert "- Row 2 looks like the rows of the list that starts in row 3." in asked[1].complaint
    assert found.lists[0].first_row == 2

    found, asked = plan(sheet_of(tmp_path, *rows), late)
    assert (len(asked), found.lists[0].first_row) == (2, 3)


@pytest.mark.parametrize("above", [["Invoice No", None, "Total"], [None], ["Opening balance"]])
def test_headings_and_titles_are_not_taken_for_an_invoice_above_the_list(tmp_path, plan, above):
    sheet = sheet_of(tmp_path, above, ["INV-1", None, 120.5])
    _, asked = plan(sheet, sheet_answer(list_at(2, A="invoice_number", C="total")))
    assert len(asked) == 1


def test_long_cells_and_wide_sheets_are_cut(tmp_path, plan):
    wide = [f"Heading {number}" for number in range(400)]
    sheet = sheet_of(tmp_path, ["word " * 100], *([wide] * 100))
    _, [question] = plan(sheet, sheet_answer(kind="other"))
    lines = question.text.splitlines()
    assert lines[1].endswith("…")
    assert len(lines[1]) < 80
    assert len(question.text) < 70_000
    assert shown_rows(question)[-1] == 101


WRONG = {
    "a column that is not there": (
        list_at(2, A="invoice_number", D="total"),
        "- The sheet has no column D.",
    ),
    "two columns for one value": (
        list_at(2, A="total", C="total"),
        "- Only one column of a list can hold the total. You named A and C.",
    ),
    "two values for one column": (
        list_at(2, column_at("C", "subtotal"), column_at("C", "total")),
        "- Column C can only hold one value. You named subtotal and total.",
    ),
    "a list that starts below the sheet": (
        list_at(9, A="invoice_number", C="total"),
        "- No list can start in row 9.",
    ),
    "a list of nothing": (
        list_at(2, B="invoice_date"),
        "- A list needs a column for the number or an amount of the invoices. If the sheet "
        "lists no invoices, it is of another kind.",
    ),
    "a sign that is not in its cell": (
        list_at(2, A="invoice_number", C="total", currencies=[sign_at("C1", "€", "EUR")]),
        "- “€” does not stand in cell C1.",
    ),
}


@pytest.mark.parametrize(("listed", "complaint"), WRONG.values(), ids=WRONG)
def test_what_cannot_be_right_is_asked_again(tmp_path, plan, listed, complaint):
    sheet = sheet_of(tmp_path, HEAD, ["INV-1", date(2026, 5, 3), 120.5])
    found, asked = plan(sheet, sheet_answer(listed), sheet_answer(LISTED))
    assert complaint in asked[1].complaint
    assert found.model_dump() == sheet_answer(LISTED)


def test_a_list_without_any_table_is_asked_again(tmp_path, plan):
    sheet = sheet_of(tmp_path, HEAD, ["INV-1", date(2026, 5, 3), 120.5])
    _, asked = plan(sheet, sheet_answer(kind="list"), sheet_answer(LISTED))
    assert "- You named no list." in asked[1].complaint


@pytest.mark.parametrize("held", ["tax", "tax_rate", "charges", "item_tax", "item_tax_rate"])
def test_taxes_and_charges_may_have_several_columns(tmp_path, plan, held):
    sheet = sheet_of(tmp_path, HEAD, ["INV-1", 9, 9])
    listed = list_at(2, A="invoice_number", B=held, C=held)
    _, asked = plan(sheet, sheet_answer(listed))
    assert len(asked) == 1


def test_an_answer_that_stays_wrong_is_not_used(tmp_path, plan):
    sheet = sheet_of(tmp_path, HEAD, ["INV-1", date(2026, 5, 3), 120.5])
    with pytest.raises(AiError) as problem:
        plan(sheet, sheet_answer(list_at(2, A="invoice_number", D="total")))
    assert problem.value.code == "unusable"


def test_a_sign_that_stays_wrong_is_left_out(tmp_path, plan):
    sheet = sheet_of(tmp_path, HEAD, ["INV-1", "GBP", 120.5])
    signs = [sign_at("C1", "€", "EUR"), sign_at("B2", "GBP", "GBP"), sign_at("?", "$", "USD")]
    listed = list_at(2, A="invoice_number", C="total", currencies=signs)
    found, asked = plan(sheet, sheet_answer(listed))
    assert len(asked) == 2
    assert [sign.code for sign in found.lists[0].currencies] == ["GBP"]


def test_a_sheet_of_another_kind_has_no_lists(tmp_path, plan):
    sheet = sheet_of(tmp_path, ["Please pay on time"], name="Notes")
    found, _ = plan(sheet, sheet_answer(LISTED, kind="other", other_rows=[1]))
    assert (found.kind, found.lists, found.other_rows) == ("other", [], [])


def test_columns_cells_and_codes_are_understood_in_small_letters(tmp_path, plan):
    sheet = sheet_of(tmp_path, HEAD, ["INV-1", None, "€ 120.50"])
    columns = [column_at(" a ", "invoice_number"), column_at("c", "total")]
    listed = list_at(2, *columns, currencies=[sign_at(" c2 ", "€", " eur ")])
    found, asked = plan(sheet, sheet_answer(listed))
    assert [column.column for column in found.lists[0].columns] == ["A", "C"]
    [sign] = found.lists[0].currencies
    assert (sign.cell, sign.code, len(asked)) == ("C2", "EUR", 1)
