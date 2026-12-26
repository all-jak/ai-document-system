"""The files the evaluation makes, and how their invoices are spread over the layouts."""

from itertools import count

from evaluation.cases import FULL, SMALL, Size, digital, made, spread_over

FLAWS = 10
"""The kinds of flaw an invoice may have: a missing value or a wrong sum."""


def flaws(case):
    [label] = case.labels
    missing = {name for name, value in label.items() if value is None}
    return frozenset(missing | set(label["expected_issues"]))


def test_sixteen_invoices_of_a_layout_show_every_flaw(tmp_path):
    found = {flaws(case) for case in digital(tmp_path, "some", ["classic"], count(40), 16)}
    assert len(found) == FLAWS + 1


def test_layouts_with_few_invoices_do_not_all_get_the_same_flaws(tmp_path):
    made = digital(tmp_path, "some", ["classic", "letter", "boxed", "strip"], count(40), 4)
    by_layout = {}
    for case in made:
        by_layout.setdefault(case.layout, set()).add(flaws(case))
    assert len(set().union(*by_layout.values())) == FLAWS + 1


def test_no_seed_is_used_for_two_invoices(tmp_path):
    seeds = count(40)
    made = digital(tmp_path, "a", ["classic", "letter"], seeds, 3)
    made += digital(tmp_path, "b", ["classic"], seeds, 2)
    assert [int(case.path.stem.rpartition("-")[2]) for case in made] == list(range(40, 48))


def test_a_few_of_many_are_taken_from_the_whole_list():
    """The public invoices are listed layout by layout, so the first few would be all alike."""
    assert spread_over(range(50), 10) == list(range(0, 50, 5))
    assert spread_over(range(26), 26) == list(range(26))
    assert spread_over(range(5), 2) == [0, 2]


def test_a_group_of_no_files_is_left_out(tmp_path):
    groups = made(tmp_path, 40, Size(unseen=(0, 0, 0), known=(1, 0, 0), forms=1))
    assert list(groups) == ["known-digital", "forms", "ledgers"]


def test_the_small_measurement_fits_into_a_day_of_a_free_model():
    """Such as 500 questions a day, of which a few are asked twice."""
    assert SMALL.invoices_read < 200 < FULL.invoices_read
