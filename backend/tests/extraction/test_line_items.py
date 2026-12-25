"""Line items: the model names one line for each, and the code finds out what belongs to it."""

import pytest

from docintel.extraction.invoices import read_invoice
from docintel.pipeline.layout import PageSource
from tests.support.ai import *  # noqa: F403
from tests.support.ai import StandIn, at, invoice_answer, item_at
from tests.unit.drawing import draw


@pytest.fixture
def read(make_assistant):
    """The line items that are read if the model names these, and what it was asked."""

    def reading(page, *items, **more):
        model = StandIn(lambda _: invoice_answer(line_items=[*items], **more))
        raw = read_invoice(make_assistant(model), [page])
        return raw.lines, model.asked

    return reading


def texts(line):
    """What was found of a line item, by column."""
    cells = {
        name: getattr(line, name) for name in ("description", "quantity", "unit_price", "amount")
    }
    return {name: cell.text for name, cell in cells.items() if cell}


def heights(lines):
    """How far down the page the amounts stand."""
    return [line.amount.box[1] for line in lines]


CHAIR = "Office chair, adjustable, with armrests and castors for hard floors"
LAMP = "Desk lamp with a dimmer and a long cable"
TALL = draw("""
    Description                     Qty     Price      Amount
    Office chair, adjustable,
    with armrests and
    castors for hard floors          10    120.00    1,200.00
    Desk lamp with a
    dimmer and
    a long cable                      2     50.00      100.00
""")


@pytest.mark.parametrize(("chair", "lamp"), [(2, 5), (4, 7), (3, 6)])
def test_the_numbers_may_stand_beside_any_line_of_a_long_description(read, chair, lamp):
    lines, asked = read(
        TALL,
        item_at(chair, CHAIR, quantity="10", unit_price="120.00", amount="1,200.00"),
        item_at(lamp, LAMP, quantity="2", unit_price="50.00", amount="100.00"),
    )

    assert [texts(line) for line in lines] == [
        {"description": CHAIR, "quantity": "10", "unit_price": "120.00", "amount": "1,200.00"},
        {"description": LAMP, "quantity": "2", "unit_price": "50.00", "amount": "100.00"},
    ]
    assert len(asked) == 1


def test_a_description_of_many_lines_is_found_from_the_line_of_its_numbers(read):
    page = draw("""
        Support for the web shop:
        monitoring,
        updates,
        backups,
        answers within a day
        and a monthly report          1     90.00     90.00
    """)
    support = "Support for the web shop: monitoring, updates, backups, answers within a day and "
    support += "a monthly report"

    [line], asked = read(
        page, item_at(6, support, quantity="1", unit_price="90.00", amount="90.00")
    )

    assert texts(line)["description"] == support
    assert len(asked) == 1


def test_numbers_above_their_description_belong_to_it(read):
    page = draw("""
        4711      2      9.00      18.00
        Widget, blue
        4712      2      9.00      18.00
        Widget, red
    """)

    lines, asked = read(
        page,
        item_at(2, "Widget, blue", quantity="2", unit_price="9.00", amount="18.00"),
        item_at(4, "Widget, red", quantity="2", unit_price="9.00", amount="18.00"),
    )

    first, second = heights(lines)
    assert first < lines[0].description.box[1] < second < lines[1].description.box[1]
    assert len(asked) == 1


@pytest.mark.parametrize("wrong_by", [-2, -1, 1, 2])
def test_lines_that_the_model_miscounted_are_put_right(read, wrong_by):
    """Every item is the same, so only the order tells which line is whose."""
    row = "Consulting      1     100.00     100.00"
    page = draw("\n".join(["Acme Ltd", "INV-77", *[row] * 8, "Net 30 days", "Thank you"]))
    items = [
        item_at(number + wrong_by, "Consulting", quantity="1", unit_price="100.00", amount="100.00")
        for number in range(3, 11)
    ]

    lines, asked = read(page, *items)

    assert len(lines) == len(set(heights(lines))) == 8
    assert heights(lines) == sorted(heights(lines))
    assert len(asked) == 1


def test_the_number_of_another_item_is_not_taken(read):
    page = draw("""
        Setup                                  included
        Training      1      90.00                90.00
        Travel        2      35.00                70.00
    """)

    lines, asked = read(
        page,
        item_at(1, "Setup", amount="90.00"),
        item_at(2, "Training", quantity="1", unit_price="90.00", amount="90.00"),
        item_at(3, "Travel", quantity="1", unit_price="35.00", amount="70.00"),
    )

    assert [texts(line) for line in lines] == [
        {"description": "Setup"},
        {"description": "Training", "quantity": "1", "unit_price": "90.00", "amount": "90.00"},
        {"description": "Travel", "unit_price": "35.00", "amount": "70.00"},
    ]
    assert [line.rejected for line in lines] == [{"amount": "90.00"}, {}, {"quantity": "1"}]
    assert "“90.00” (amount of a line item, line 1)" in asked[1].complaint


def test_a_total_is_not_taken_for_the_amount_of_the_last_item(read):
    page = draw("""
        Training      1      90.00                90.00
        Setup
        Thank you
        Total                                    120.00
    """)

    lines, _ = read(
        page,
        item_at(1, "Training", quantity="1", unit_price="90.00", amount="90.00"),
        item_at(2, "Setup", amount="120.00"),
        total=at(4, "120.00"),
    )

    assert texts(lines[1]) == {"description": "Setup"}
    assert lines[1].rejected == {"amount": "120.00"}


def test_two_items_may_stand_side_by_side(read):
    page = draw("""
        Tea      2.40          Cake      3.10
        Milk     0.30          Fork      0.10
    """)

    lines, asked = read(
        page,
        item_at(1, "Tea", amount="2.40"),
        item_at(1, "Cake", amount="3.10"),
        item_at(2, "Milk", amount="0.30"),
        item_at(2, "Fork", amount="0.10"),
    )

    assert [line.amount.text for line in lines] == ["2.40", "3.10", "0.30", "0.10"]
    assert len(asked) == 1


def test_items_keep_the_order_of_the_answer(read):
    """Such as those of a page with two columns, of which the first one is read first."""
    page = draw("""
        Tea      2.40          Cake      3.10
        Milk     0.30          Fork      0.10
    """)

    lines, asked = read(
        page,
        item_at(1, "Tea", amount="2.40"),
        item_at(2, "Milk", amount="0.30"),
        item_at(1, "Cake", amount="3.10"),
        item_at(2, "Fork", amount="0.10"),
    )

    assert [line.amount.text for line in lines] == ["2.40", "0.30", "3.10", "0.10"]
    assert len(asked) == 1


def test_an_item_that_is_not_printed_is_reported_and_not_dropped(read):
    page = draw("Widget      9.00\nTotal      9.00")

    lines, _ = read(
        page,
        item_at(1, "Widget", amount="9.00"),
        item_at(1, "Gadget", quantity="3", amount="77.00", tax_rates=["19%"], taxes=["1.71"]),
    )

    assert texts(lines[1]) == {}
    assert lines[1].rejected == {
        "description": "Gadget",
        "quantity": "3",
        "tax_rate": "19%",
        "tax": "1.71",
        "amount": "77.00",
    }


def test_a_line_number_that_does_not_exist_does_no_harm(read):
    page = draw("Widget      9.00\nGadget      5.00")

    lines, _ = read(page, item_at(0, "Widget", amount="9.00"), item_at(99, "Gadget", amount="5.00"))

    assert [line.amount.text for line in lines] == ["9.00", "5.00"]


def test_an_item_goes_on_across_pages(make_assistant):
    pages = [
        draw("Widget      9.00\nOffice chair, adjustable,", number=1),
        draw("with armrests      120.00\nTotal      129.00", number=2),
    ]
    chair = item_at(2, "Office chair, adjustable, with armrests", amount="120.00")
    items = [item_at(1, "Widget", amount="9.00"), chair]
    model = StandIn(lambda _: invoice_answer(line_items=items, total=at(4, "129.00")))

    raw = read_invoice(make_assistant(model), pages)

    assert (raw.lines[1].amount.text, raw.lines[1].amount.page) == ("120.00", 2)


def test_misread_numbers_of_a_scan_are_looked_for_beside_the_whole_description(read):
    page = draw(
        """
        Office chair, adjustable,
        with armrests and
        castors for hard floors          10    12O.00    1,200.00
        """,
        source=PageSource.OCR,
    )

    [line], _ = read(page, item_at(1, CHAIR, quantity="10", unit_price="120.00", amount="1,200.00"))

    assert (line.quantity.text, line.amount.text) == ("10", "1,200.00")
    assert line.unit_price is None or line.unit_price.doubt


def test_items_of_a_page_without_recognised_text_are_reported(make_assistant):
    items = [item_at(1, "Widget", amount="9.00")]
    model = StandIn(lambda _: invoice_answer(line_items=items, total=at(1, "9.00")))

    raw = read_invoice(make_assistant(model), [draw("", source=PageSource.OCR)])

    assert raw.rejected == {"total": "9.00"}
    assert [line.rejected for line in raw.lines] == [{"description": "Widget", "amount": "9.00"}]
