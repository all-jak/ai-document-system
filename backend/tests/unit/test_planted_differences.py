"""The evaluation plants differences between two files. These tests check its own bookkeeping."""

from evaluation.crosschecks import MISSING, plant, reported, score
from evaluation.synthetic import make_spec

SPECS = [make_spec(seed, "classic") for seed in range(40)]
EXTRA = [make_spec(seed, "classic") for seed in range(100, 103)]


def test_everything_that_was_not_touched_is_the_same_on_both_sides():
    planted = plant(SPECS, EXTRA, seed=1)
    touched = {left for left, _, _ in planted.findings}
    assert len(touched - {None}) == 16
    for left, right in planted.links.items():
        same = planted.right[right] == SPECS[left]
        assert same is (left not in touched)


def test_every_kind_of_difference_is_named_by_the_fields_it_changes():
    planted = plant(SPECS, EXTRA, seed=1)
    fields = {name for _, _, name in planted.findings}
    assert fields == {
        "invoice_number",
        "invoice_date",
        "supplier_name",
        "tax",
        "subtotal",
        "total",
        MISSING,
    }
    for left, right, name in planted.findings:
        if left is None:
            assert planted.right[right] in EXTRA
        elif right is None:
            assert SPECS[left] not in planted.right
        elif name == "invoice_date":
            assert planted.right[right].issued != SPECS[left].issued


def test_lines_differ_only_where_both_sides_have_lines():
    planted = plant(SPECS, EXTRA, seed=1, lines=True)
    assert "line_items" in {name for _, _, name in planted.findings}


def test_an_invoice_that_nothing_would_identify_any_more_is_left_as_it_is():
    for missing in ("invoice_number", "invoice_date", "total"):
        specs = [make_spec(seed, "classic", omit=(missing,)) for seed in range(20)]
        planted = plant(specs, [], seed=1)
        assert planted.findings == frozenset()
        assert set(planted.right) == set(specs)


def test_an_invoice_that_prints_no_subtotal_is_left_as_it_is():
    """The amount before tax is one of the things to change, and it has to be there for that."""
    specs = [make_spec(seed, "classic", omit=("subtotal",)) for seed in range(20)]
    planted = plant(specs, [], seed=1)
    assert planted.findings == frozenset()
    assert set(planted.right) == set(specs)


def test_a_value_that_only_one_side_states_is_not_a_difference():
    specs = [make_spec(seed, "classic", omit=("tax",)) for seed in range(40)]
    planted = plant(specs, [], seed=1)
    assert any(planted.right[there].tax for there in planted.links.values())
    assert "tax" not in {name for _, _, name in planted.findings}


def side(number, total="5"):
    return {"page": number, "row": None, "total": total}


def test_a_report_is_held_against_what_was_planted():
    pairs = [
        {"left": side(1), "right": side(2), "differences": []},
        {
            "left": side(2),
            "right": side(1),
            "differences": [
                {"field": "net_amount"},
                {"field": "line_items.0.amount"},
                {"field": "line_items.0.quantity"},
            ],
        },
        {"left": side(3), "right": None, "differences": []},
        {"left": None, "right": side(3), "differences": []},
    ]
    place = lambda invoice: invoice["page"] - 1  # noqa: E731
    links, findings = reported(pairs, place, place)
    assert links == {0: 1, 1: 0}
    assert findings == {
        (1, 0, "subtotal"),
        (1, 0, "line_items"),
        (2, None, MISSING),
        (None, 2, MISSING),
    }
    result = score({0: 1, 1: 0, 2: 2}, {(1, 0, "subtotal"), (1, 0, "total")}, links, findings)
    assert result == {
        "pairs": 3,
        "pairs_right": 2,
        "planted": 2,
        "found": 1,
        "false_alarms": 3,
    }


def test_planting_is_repeatable():
    assert plant(SPECS, EXTRA, seed=3) == plant(SPECS, EXTRA, seed=3)


def test_a_ledger_books_the_amount_before_tax_even_if_the_total_is_wrong():
    spec = make_spec(3, "classic", fault="total")
    assert spec.net == spec.subtotal - spec.discount + spec.shipping
    assert spec.net + spec.tax != spec.total
