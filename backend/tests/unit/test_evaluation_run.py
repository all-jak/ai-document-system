"""Small parts of the evaluation that everything else in it depends on."""

from pathlib import Path

import pytest
from evaluation.cases import Case
from evaluation.client import Installation
from evaluation.run import Handled, Run, spread
from evaluation.scoring import Found

from docintel.domain.invoice import Invoice


def handled(pairs, layout="", **document) -> Handled:
    return Handled(Case(Path("batch.pdf"), [], layout=layout), document, pairs)


def judged(*files):
    return Run(system=None, folder=Path(), first=0).judge("Some files", files)


def test_a_spread_says_what_half_and_nearly_all_of_the_values_stay_below():
    assert spread(range(101)) == {"count": 101, "half": 50, "p95": 95, "longest": 100}


@pytest.mark.parametrize("values", [[4], [4, 4]])
def test_a_spread_of_very_few_values_is_no_error(values):
    assert spread(values) == {"count": len(values), "half": 4, "p95": 4, "longest": 4}


def test_a_file_took_the_time_from_the_first_worker_to_the_last():
    one = handled(
        [],
        uploaded_at="2026-12-24T01:00:00+01:00",
        started_at="2026-12-24T01:00:07.250000+01:00",
        finished_at="2026-12-24T01:01:08.500000+01:00",
    )
    assert one.seconds == 61.25


def test_every_invoice_that_was_found_has_a_place_in_the_file():
    first, third, extra = (Found(Invoice(), id=name) for name in ("a", "c", "x"))
    one = handled([({}, first), ({}, None), ({}, third), (None, extra)])
    assert one.places == {"a": 0, "c": 2, "x": 3}


def test_each_layout_is_counted_on_its_own():
    """So that one layout that fails can't hide behind the others."""
    state = {"kind": "pdf", "status": "completed", "page_count": 1, "pages_failed": 0}
    right = ({"total": None}, Found(Invoice()))
    wrong = ({"total": "5.00"}, Found(Invoice()))
    result = judged(
        handled([right], "letter", **state),
        handled([wrong], "letter", **state),
        handled([right], "strip", **state),
    )
    assert result["layouts"] == {
        "letter": {"invoices": 2, "all_right": 1},
        "strip": {"invoices": 1, "all_right": 1},
    }


def test_only_documents_that_are_printed_have_pages():
    state = {"status": "completed", "pages_failed": 0}
    result = judged(
        handled([], kind="pdf", page_count=12, **state),
        handled([], kind="spreadsheet", page_count=26, **state),
    )
    assert (result["files"], result["pages"]) == (2, 12)


def test_it_stops_when_the_model_may_not_be_asked_any_more(monkeypatch):
    """What nobody read is no mistake in reading."""
    file = {"id": "a", "status": "failed", "indexed": False}
    system = Installation.__new__(Installation)

    def ended(code):
        said = file | {"error_code": code, "error_message": "No quota left."}
        monkeypatch.setattr(system, "get", lambda *_, **__: {"items": [said], "next": None})
        return system.wait(["a"])

    assert ended("corrupt_file")["a"]["error_code"] == "corrupt_file"
    with pytest.raises(SystemExit, match="No quota left"):
        ended("out_of_credit")
