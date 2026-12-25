from decimal import Decimal

import pytest

from docintel.domain.invoice import DocumentType
from docintel.domain.sums import fits, proven_amounts

from .builders import invoice, line

PLAIN = {"quantity": None, "unit_price": None}


def amounts(**values):
    return {name: None if value is None else Decimal(value) for name, value in values.items()}


def test_a_total_that_fits_proves_what_it_was_made_of():
    fits = invoice(
        line_items=[], **amounts(subtotal="100.00", tax="10.00", shipping="5.00", total="115.00")
    )
    assert proven_amounts(fits) == {"subtotal", "tax", "shipping", "total"}


def test_what_the_subtotal_already_includes_is_not_added_again():
    fits = invoice(
        line_items=[line(**PLAIN)],
        **amounts(shipping="5.00", subtotal="105.00", tax="10.00", total="115.00"),
    )
    assert proven_amounts(fits) == {
        "line_items.0.amount",
        "shipping",
        "subtotal",
        "tax",
        "total",
    }


def test_a_total_that_is_a_cent_off_proves_nothing():
    off = invoice(line_items=[], **amounts(subtotal="100.00", tax="10.00", total="110.01"))
    assert proven_amounts(off) == set()


def test_a_missing_amount_leaves_nothing_to_compare_with():
    assert proven_amounts(invoice(line_items=[], subtotal=None, tax=None)) == set()


def test_quantity_times_price_proves_a_line():
    alone = invoice(line_items=[line(), line(amount="99.00")], subtotal=None, total=None)
    assert proven_amounts(alone) == {
        "line_items.0.quantity",
        "line_items.0.unit_price",
        "line_items.0.amount",
    }


def test_rounded_products_count_as_exact():
    rounded = line(quantity="3", unit_price="0.335", amount="1.01")
    found = proven_amounts(invoice(line_items=[rounded], subtotal=None, total=None))
    assert "line_items.0.amount" in found


@pytest.mark.parametrize(
    ("cells", "also"),
    [
        ({"discount_rate": "10", "amount": "90.00"}, {"discount_rate"}),
        ({"discount": "10.00", "amount": "90.00"}, {"discount"}),
        ({"tax": "20.00", "amount": "120.00"}, {"tax"}),
        ({"discount": "10.00", "tax_rate": "20", "amount": "108.00"}, {"discount", "tax_rate"}),
        ({"discount": "10.00", "tax": "20.00", "amount": "100.00"}, None),
        ({"amount": "-100.00"}, None),
    ],
)
def test_a_line_that_fits_proves_its_discount_and_tax_as_well(cells, also):
    """If they are part of it. Its sign belongs to the sum of the lines."""
    found = proven_amounts(invoice(line_items=[line(**cells)], subtotal=None, total=None))
    columns = set() if also is None else {"quantity", "unit_price", "amount"} | also
    assert found == {f"line_items.0.{column}" for column in columns}


@pytest.mark.parametrize(
    ("rate", "includes_it"), [({"tax_rate": "8.5"}, "108540"), ({"discount_rate": "8.5"}, "91540")]
)
def test_a_rounded_rate_gives_slack_to_no_amount_without_it(rate, includes_it):
    """A rate of 8.5 % may stand for 8.54 %. That says nothing about the amount before."""
    one = {"quantity": "1", "unit_price": "100000", **rate}
    assert fits(line(**one, amount=includes_it), Decimal("0.01"), reduced_below=True)
    assert not fits(line(**one, amount="100040"), Decimal("0.01"), reduced_below=True)


def test_a_credit_note_proves_its_amounts_with_any_signs():
    credit = invoice(
        DocumentType.CREDIT_NOTE,
        line_items=[line(**PLAIN)],
        **amounts(subtotal="100.00", tax="20.00", total="-120.00"),
    )
    assert proven_amounts(credit) == {"line_items.0.amount", "subtotal", "tax", "total"}


def test_lines_that_add_up_to_the_subtotal_prove_each_other():
    lines = [line(amount="60.00", **PLAIN), line(amount="40.00", **PLAIN)]
    found = proven_amounts(invoice(line_items=lines, tax=None, total=None))
    assert found == {"line_items.0.amount", "line_items.1.amount", "subtotal"}


@pytest.mark.parametrize(
    ("values", "also"),
    [
        ({"tax": "10.00", "total": "110.00"}, {"tax"}),
        ({"tax": "9.09", "total": "100.00"}, set()),
        ({"tax": None, "discount": "5.00", "total": "95.00"}, {"discount"}),
    ],
)
def test_without_a_subtotal_the_lines_lead_to_the_total(values, also):
    receipt = invoice(line_items=[line(**PLAIN)], subtotal=None, **amounts(**values))
    assert proven_amounts(receipt) == {"line_items.0.amount", "total", *also}


def test_a_line_without_an_amount_proves_no_sum():
    lines = [line(amount=None, **PLAIN), line(**PLAIN)]
    assert proven_amounts(invoice(line_items=lines, tax=None, total=None)) == set()
