import time
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from docintel.domain.reconcile import PairStatus, as_credit, reconcile
from tests.unit.builders import entry, line


def only(result):
    assert len(result.pairs) == 1
    return result.pairs[0]


def test_identical_entries_match_on_invoice_number():
    pair = only(reconcile([entry("a")], [entry("b", invoice_number="inv 1001")]))
    assert pair.status is PairStatus.MATCHED
    assert pair.matched_on == "invoice number"
    assert pair.differences == []


def test_a_different_total_is_reported_with_the_gap():
    pair = only(reconcile([entry("a")], [entry("b", total=Decimal("101.00"))]))
    assert pair.status is PairStatus.MISMATCHED
    assert [(d.field, d.left, d.right, d.delta) for d in pair.differences] == [
        ("total", "110.00", "101.00", Decimal("-9.00"))
    ]


def test_entries_on_one_side_only_are_listed():
    result = reconcile(
        [entry("a"), entry("b", invoice_number="INV-2002")],
        [entry("c"), entry("d", invoice_number="INV-3003", total=Decimal("5.00"))],
    )
    assert {(p.status, p.left_id, p.right_id) for p in result.pairs} == {
        (PairStatus.MATCHED, "a", "c"),
        (PairStatus.LEFT_ONLY, "b", None),
        (PairStatus.RIGHT_ONLY, None, "d"),
    }


def test_a_number_misread_by_ocr_still_matches_but_is_shown():
    pair = only(reconcile([entry("a", invoice_number="INV-1OO1")], [entry("b")]))
    assert pair.status is PairStatus.MISMATCHED
    assert pair.matched_on == "similar invoice number"
    assert [d.field for d in pair.differences] == ["invoice_number"]


def test_missing_number_falls_back_to_supplier_date_and_total():
    pair = only(reconcile([entry("a", invoice_number=None)], [entry("b")]))
    assert pair.matched_on == "supplier, date and total"
    assert pair.status is PairStatus.MATCHED
    assert "invoice_number" in pair.not_compared


def test_a_shared_number_from_different_suppliers_is_not_a_match():
    result = reconcile([entry("a")], [entry("b", supplier_name="Initech", total=Decimal("7.00"))])
    assert {p.status for p in result.pairs} == {PairStatus.LEFT_ONLY, PairStatus.RIGHT_ONLY}


def test_a_shorter_name_is_neither_a_conflict_nor_a_difference():
    full = entry("a", supplier_name="Oakline Office Supplies GmbH & Co. KG")
    short = entry("b", supplier_name="Oakline", customer_name="Globex", total=Decimal("101.00"))
    pair = only(reconcile([full], [short]))
    assert pair.matched_on == "invoice number"
    assert [d.field for d in pair.differences] == ["total"]


@pytest.mark.parametrize(
    ("ours", "theirs"),
    [("INV-10045", "10045"), ("00012345", "12345"), ("RE-2026-0815", "815")],
)
class TestNumbersThatLackTheirBeginning:
    """Ledgers leave out what all numbers begin with, and Excel takes away zeros."""

    def test_they_are_the_same_number(self, ours, theirs):
        one, other = entry("a", invoice_number=ours), entry("b", invoice_number=theirs)
        pair = only(reconcile([one], [other]))
        assert pair.status is PairStatus.MATCHED
        assert pair.matched_on == "similar invoice number"

    @pytest.mark.parametrize(
        ("field", "wrong"), [("total", Decimal("101.00")), ("invoice_date", date(2026, 3, 15))]
    )
    def test_a_wrong_value_is_a_difference_of_the_same_invoice(self, ours, theirs, field, wrong):
        other = entry("b", invoice_number=theirs, **{field: wrong})
        pair = only(reconcile([entry("a", invoice_number=ours)], [other]))
        assert [d.field for d in pair.differences] == [field]

    def test_too_little_in_common_is_not_enough(self, ours, theirs):
        other = entry(
            "b", invoice_number=theirs, total=Decimal("7.00"), invoice_date=date(2026, 1, 1)
        )
        result = reconcile([entry("a", invoice_number=ours)], [other])
        assert {p.status for p in result.pairs} == {PairStatus.LEFT_ONLY, PairStatus.RIGHT_ONLY}


def test_an_invoice_booked_under_another_number_is_found_and_the_number_shown():
    booked = entry("b", invoice_number="815/2026")
    pair = only(reconcile([entry("a", invoice_number="2026/0815")], [booked]))
    assert pair.matched_on == "supplier, date and total"
    assert [d.field for d in pair.differences] == ["invoice_number"]


def test_an_entry_without_a_number_fits_better_than_one_with_another():
    other, without = entry("b", invoice_number="X-9"), entry("c", invoice_number=None)
    result = reconcile([entry("a")], [other, without])
    assert [(p.left_id, p.right_id) for p in result.pairs] == [("a", "c"), (None, "b")]


def test_fields_a_ledger_does_not_have_are_not_differences():
    ledger = entry("b", customer_name=None, subtotal=None, tax=None)
    pair = only(reconcile([entry("a")], [ledger]))
    assert pair.status is PairStatus.MATCHED
    assert set(pair.not_compared) >= {"customer_name", "subtotal", "tax"}


def test_a_ledger_books_the_net_amount_after_shipping_and_discount():
    """The invoice prints 100 plus 25 shipping. The ledger only has 125 net."""
    printed = entry("a", net=Decimal("125.00"), total=Decimal("135.00"))
    booked = entry("b", subtotal=Decimal("125.00"), total=Decimal("135.00"))
    assert only(reconcile([printed], [booked])).status is PairStatus.MATCHED
    assert only(reconcile([booked], [printed])).status is PairStatus.MATCHED


def test_a_wrong_net_amount_in_a_ledger_is_a_difference():
    booked = entry("b", subtotal=Decimal("90.00"))
    pair = only(reconcile([entry("a")], [booked]))
    assert [difference.field for difference in pair.differences] == ["subtotal"]


def test_a_wrong_net_amount_is_held_against_the_net_amount():
    """100 less 20 discount is 80. A ledger with 79 is 1 too low, not 21."""
    printed = entry("a", net=Decimal("80.00"), total=Decimal("88.00"))
    booked = entry("b", subtotal=Decimal("79.00"), total=Decimal("88.00"))

    def told(left, right):
        pair = only(reconcile([left], [right]))
        return [(d.field, d.left, d.right, d.delta) for d in pair.differences]

    assert told(printed, booked) == [("net_amount", "80.00", "79.00", Decimal("-1.00"))]
    assert told(booked, printed) == [("net_amount", "79.00", "80.00", Decimal("1.00"))]


def test_a_wrong_subtotal_is_held_against_the_subtotal_if_that_is_closer():
    printed = entry("a", net=Decimal("80.00"), total=Decimal("88.00"))
    booked = entry("b", subtotal=Decimal("101.00"), total=Decimal("88.00"))
    [difference] = only(reconcile([printed], [booked])).differences
    assert (difference.field, difference.delta) == ("subtotal", Decimal("1.00"))


def test_two_invoices_with_a_discount_are_compared_by_what_is_printed():
    one = entry("a", net=Decimal("95.00"), total=Decimal("104.50"))
    other = entry("b", subtotal=Decimal("110.00"), net=Decimal("104.00"), total=Decimal("104.50"))
    [difference] = only(reconcile([one], [other])).differences
    assert (difference.field, difference.delta) == ("subtotal", Decimal("10.00"))


class TestUnroundedAmounts:
    """A formula leaves 17.498 in a cell that shows 17.50."""

    booked = entry("b", tax=Decimal("17.4980"), total=Decimal("104.9880"))
    printed = entry("a", tax=Decimal("17.50"), total=Decimal("104.99"))

    def test_they_are_equal_to_what_is_printed(self):
        pair = only(reconcile([self.printed], [self.booked]))
        assert (pair.status, pair.differences) == (PairStatus.MATCHED, [])

    @pytest.mark.parametrize("currency", ["USD", "KWD", None])
    def test_they_find_their_invoice_without_a_number(self, currency):
        printed = replace(self.printed, invoice_number=None, currency=currency)
        booked = replace(self.booked, currency=None)
        pair = only(reconcile([printed], [booked]))
        assert pair.matched_on == "supplier, date and total"

    def test_net_amounts_are_compared_in_the_same_way(self):
        printed = replace(self.printed, subtotal=Decimal("97.49"), net=Decimal("87.49"))
        booked = replace(self.booked, subtotal=Decimal("87.4900") - Decimal("0.0020"))
        assert only(reconcile([printed], [booked])).status is PairStatus.MATCHED

    def test_a_difference_shows_what_the_cell_says(self):
        printed = replace(self.printed, total=Decimal("110.00"))
        [difference] = only(reconcile([printed], [self.booked])).differences
        assert (difference.left, difference.right) == ("110.00", "104.988")
        assert difference.delta == Decimal("-5.012")

    @pytest.mark.parametrize(
        ("currencies", "one", "other", "same"),
        [
            (("USD", "USD"), "10.00", "10.01", False),
            (("USD", None), "10.004", "9.996", True),
            (("JPY", None), "12346", "12345.6", True),
            (("JPY", None), "12346", "12347", False),
            ((None, "KWD"), "1.234", "1.231", False),
            ((None, "KWD"), "1.234", "1.2341", True),
            ((None, None), "10.00", "9.998", True),
            ((None, None), "1.234", "1.231", False),
        ],
    )
    def test_the_currency_decides_how_exact_an_amount_is(self, currencies, one, other, same):
        left = entry("a", currency=currencies[0], total=Decimal(one))
        right = entry("b", currency=currencies[1], total=Decimal(other))
        pair = only(reconcile([left], [right]))
        assert [difference.field for difference in pair.differences] == ([] if same else ["total"])

    def test_line_items_are_compared_in_the_same_way(self):
        def told(one, other):
            left, right = (
                entry(id, line_items=(line("Paper", *each),))
                for id, each in (("a", one), ("b", other))
            )
            return [
                d.field.rpartition(".")[2] for d in only(reconcile([left], [right])).differences
            ]

        assert told(("2", "8.75", "17.50"), ("2", "8.7490", "17.4980")) == []
        assert told(("1.33", "60.00", "80.00"), ("1.333333", "60.00", "79.99998")) == []
        assert told(("1000", "0.0125", "12.50"), ("1000", "0.0126", "12.60")) == [
            "unit_price",
            "amount",
        ]
        assert told(("1", None, None), ("1.25", None, None)) == ["quantity"]


class TestMissingTotals:
    """The same number and date don't show that two invoices come to the same."""

    def test_a_total_that_could_not_be_read_is_a_difference(self):
        booked = entry("b", total=None, lacks_total=True)
        for left, right, said in (
            (entry("a"), booked, ("110.00", None)),
            (booked, entry("a"), (None, "110.00")),
        ):
            pair = only(reconcile([left], [right]))
            assert pair.status is PairStatus.MISMATCHED
            [difference] = pair.differences
            assert (difference.field, difference.left, difference.right) == ("total", *said)
            assert difference.delta is None
            assert "total" not in pair.not_compared

    def test_a_list_without_totals_is_compared_by_its_net_amounts(self):
        pair = only(reconcile([entry("a")], [entry("b", tax=None, total=None)]))
        assert pair.status is PairStatus.MATCHED
        assert {"tax", "total"} <= set(pair.not_compared)

    def test_two_totals_that_could_not_be_read_say_nothing_about_each_other(self):
        left, right = (entry(id, total=None, lacks_total=True) for id in "ab")
        assert only(reconcile([left], [right])).status is PairStatus.MATCHED

    @pytest.mark.parametrize(
        ("left", "right", "field", "said"),
        [
            ({"subtotal": None}, {"total": None}, "total", ("110.00", None)),
            ({"total": None}, {"total": None, "subtotal": None}, "subtotal", ("100.00", None)),
            ({"total": None, "subtotal": None}, {"total": None}, "subtotal", (None, "100.00")),
            (
                {"total": None, "subtotal": None},
                {"total": None, "subtotal": None},
                "total",
                (None, None),
            ),
        ],
    )
    def test_without_any_amount_to_compare_nothing_is_equal(self, left, right, field, said):
        pair = only(reconcile([entry("a", **left)], [entry("b", **right)]))
        assert pair.status is PairStatus.MISMATCHED
        [difference] = pair.differences
        assert (difference.field, difference.left, difference.right) == (field, *said)
        assert field not in pair.not_compared


class TestCreditNotes:
    """Some print the amounts of a credit note with a minus, some without. A ledger books
    them with one."""

    paper = line("Paper", "2", "50.00", "100.00")
    returned = line("Paper", "-2", "50.00", "-100.00")

    def test_their_amounts_are_negative_however_they_are_printed(self):
        printed = entry("a", net=Decimal("95.00"), line_items=(self.paper,))
        counted = as_credit(printed)
        assert (counted.subtotal, counted.net) == (Decimal("-100.00"), Decimal("-95.00"))
        assert (counted.tax, counted.total) == (Decimal("-10.00"), Decimal("-110.00"))
        assert [item.amount for item in counted.line_items] == [Decimal("-100.00")]
        with_minus = replace(counted, line_items=(self.returned,))
        assert as_credit(with_minus) == with_minus

    def test_values_that_are_missing_stay_missing(self):
        nothing = entry("a", subtotal=None, tax=None, total=None, line_items=(line(amount=None),))
        assert as_credit(nothing) == nothing

    def test_a_line_that_takes_something_back_keeps_the_opposite_sign(self):
        fee = line("Restocking fee", "1", "-5.00", "-5.00")
        printed = entry("a", line_items=(self.paper, fee))
        assert [item.amount for item in as_credit(printed).line_items] == [
            Decimal("-100.00"),
            Decimal("5.00"),
        ]

    def test_one_booked_with_a_minus_is_equal(self):
        printed = as_credit(entry("a", line_items=(self.paper,)))
        booked = entry(
            "b",
            subtotal=Decimal("-100.00"),
            tax=Decimal("-10.00"),
            total=Decimal("-110.00"),
            line_items=(self.returned,),
        )
        result = reconcile([printed], [booked])
        assert only(result).status is PairStatus.MATCHED
        assert (
            result.summary.left_total == result.summary.right_total == {"USD": Decimal("-110.00")}
        )

    def test_it_does_not_matter_whether_the_quantity_or_the_price_is_negative(self):
        other = line("Paper", "2", "-50.00", "-100.00")
        left, right = (
            entry(id, line_items=(item,)) for id, item in (("a", self.returned), ("b", other))
        )
        assert only(reconcile([left], [right])).differences == []

    def test_one_booked_like_an_invoice_is_a_difference(self):
        pair = only(reconcile([as_credit(entry("a"))], [entry("b")]))
        assert [(d.field, d.left, d.right) for d in pair.differences] == [
            ("subtotal", "-100.00", "100.00"),
            ("tax", "-10.00", "10.00"),
            ("total", "-110.00", "110.00"),
        ]


def test_a_repeated_number_pairs_with_the_closest_entry():
    result = reconcile(
        [entry("a", total=Decimal("50.00")), entry("b")],
        [entry("c")],
    )
    matched = next(p for p in result.pairs if p.status is PairStatus.MATCHED)
    assert (matched.left_id, matched.right_id) == ("b", "c")


def test_line_items_are_compared_when_both_sides_have_them():
    left = entry("a", line_items=(line("Paper"), line("Toner", "1", "20.00", "20.00")))
    right = entry("b", line_items=(line("Paper A4", "3", "50.00", "150.00"),))
    pair = only(reconcile([left], [right]))
    assert {(d.field, d.left, d.right) for d in pair.differences} == {
        ("line_items.0.quantity", "2", "3"),
        ("line_items.0.amount", "100.00", "150.00"),
        ("line_items.1", "Toner", None),
    }


def test_a_line_that_moved_is_named_on_both_sides():
    left = entry("a", line_items=(line("Paper"), line("Toner", "1", "20.00", "20.00")))
    right = entry("b", line_items=(line("Toner", "1", "25.00", "25.00"), line("Paper")))
    pair = only(reconcile([left], [right]))
    assert [(d.field, d.right_field) for d in pair.differences] == [
        ("line_items.1.unit_price", "line_items.0.unit_price"),
        ("line_items.1.amount", "line_items.0.amount"),
    ]


def test_a_gap_has_no_more_digits_than_it_needs():
    """The database hands out amounts with four decimals and quantities with six."""
    left = entry("a", total=Decimal("10.0000"), line_items=(line("Paper", "2.000000"),))
    right = entry("b", total=Decimal("12.5000"), line_items=(line("Paper", "3.500000"),))
    pair = only(reconcile([left], [right]))
    assert {d.field: str(d.delta) for d in pair.differences} == {
        "total": "2.50",
        "line_items.0.quantity": "1.5",
    }


def test_the_summary_adds_up_both_sides():
    result = reconcile(
        [entry("a"), entry("b", invoice_number="INV-2", total=Decimal("50.00"))],
        [entry("c", invoice_date=date(2026, 3, 15))],
    )
    assert result.summary.matched == 0
    assert result.summary.mismatched == 1
    assert result.summary.left_only == 1
    assert result.summary.right_only == 0
    assert result.summary.left_total == {"USD": Decimal("160.00")}
    assert result.summary.right_total == {"USD": Decimal("110.00")}


def test_an_entry_without_a_currency_counts_in_the_one_of_its_partner():
    result = reconcile(
        [entry("a"), entry("b", invoice_number="INV-2", currency="EUR")],
        [
            entry("c", currency=None),
            entry("d", invoice_number="INV-2", currency=None),
            entry("e", invoice_number="INV-3", currency=None, total=Decimal("7.00")),
        ],
    )
    assert result.summary.left_total == {"USD": Decimal("110.00"), "EUR": Decimal("110.00")}
    assert result.summary.right_total == {
        "USD": Decimal("110.00"),
        "EUR": Decimal("110.00"),
        "unknown": Decimal("7.00"),
    }


def test_sums_are_made_of_rounded_amounts():
    """As anybody would add up what the cells show."""
    left = [entry(f"l{i}", invoice_number=f"INV-{i}", total=Decimal("104.99")) for i in range(50)]
    right = [entry(f"r{i}", invoice_number=f"INV-{i}", total=Decimal("104.988")) for i in range(50)]
    summary = reconcile(left, right).summary
    assert summary.left_total == summary.right_total == {"USD": Decimal("5249.50")}


def test_invoices_whose_totals_were_not_compared_are_in_neither_sum():
    """Against a list of net amounts, the sum of all totals would seem to be missing."""
    result = reconcile(
        [entry("a"), entry("b", invoice_number="INV-2", total=Decimal("50.00"))],
        [entry("c", total=None)],
    )
    assert result.summary.left_total == {"USD": Decimal("50.00")}
    assert result.summary.right_total == {}
    unreadable = reconcile([entry("a")], [entry("c", total=None, lacks_total=True)]).summary
    assert (unreadable.left_total, unreadable.right_total) == ({"USD": Decimal("110.00")}, {})


def test_ten_thousand_entries_reconcile_quickly():
    left = [entry(f"l{i}", invoice_number=f"INV-{i:06}") for i in range(5000)]
    right = [entry(f"r{i}", invoice_number=f"INV-{i:06}") for i in range(100, 5100)]
    started = time.perf_counter()
    result = reconcile(left, right)
    assert result.summary.matched == 4900
    assert time.perf_counter() - started < 5


def test_thousands_of_equal_entries_without_a_number_are_paired_quickly():
    """The same monthly fee for every customer: supplier, date and total are all alike."""
    left = [entry(f"l{i}", invoice_number=None) for i in range(3000)]
    right = [entry(f"r{i}", invoice_number=None) for i in range(3000)]
    started = time.perf_counter()
    assert reconcile(left, right).summary.matched == 3000
    assert time.perf_counter() - started < 5


def test_among_many_candidates_the_closest_still_wins():
    """Too many combinations to look at all of them, but the right one is near."""
    left = [entry(f"l{i}", invoice_number=None, subtotal=Decimal(i)) for i in range(400)]
    right = [entry(f"r{i}", invoice_number=None, subtotal=Decimal(i)) for i in range(400)]
    result = reconcile(left, right)
    assert {(p.left_id[1:], p.right_id[1:]) for p in result.pairs} == {
        (str(i), str(i)) for i in range(400)
    }


def test_invoices_with_thousands_of_lines_are_compared_quickly():
    lines = [line(f"Part {i:05}", "1", "2.00", "2.00") for i in range(3000)]
    changed = [*lines[:-1], line("Part 02999", "1", "3.00", "3.00")]
    started = time.perf_counter()
    pair = only(
        reconcile([entry("a", line_items=tuple(lines))], [entry("b", line_items=tuple(changed))])
    )
    assert [(d.field, d.delta) for d in pair.differences] == [
        ("line_items.2999.unit_price", Decimal("1.00")),
        ("line_items.2999.amount", Decimal("1.00")),
    ]
    assert time.perf_counter() - started < 5
