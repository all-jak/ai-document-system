"""Files whose invoices came before, such as the supplier's copies for a cross-check."""

import pytest

from docintel.db.types import DocumentStatus, ReviewStatus
from docintel.services import comparisons, documents, invoices, library, reviews
from docintel.services.errors import Conflict, NotFound
from docintel.services.library import Copies
from tests.support.files import invoice_pdf, ledger

pytestmark = pytest.mark.services

PASSED, WAITS, SET_ASIDE = (
    ReviewStatus.PASSED,
    ReviewStatus.NEEDS_REVIEW,
    ReviewStatus.REJECTED,
)


@pytest.fixture
def files(bench):
    """The second file repeats two invoices of the first, and has a new one, twice."""
    return bench.process("ours.pdf", invoice_pdf(1, 2, 3)), bench.process(
        "theirs.pdf", invoice_pdf(1, 2, 4, 4)
    )


def states(bench, document_id):
    return [record.review_status for record in bench.records(document_id)]


def test_all_copies_of_invoices_in_other_files_are_set_aside_together(bench, files, ana):
    ours, theirs = files
    assert states(bench, theirs) == [WAITS, WAITS, PASSED, WAITS]
    assert reviews.decide_copies(bench.runtime, theirs, "rejected", user_id=ana) == 2
    # The invoice that is in this file twice is another matter.
    assert states(bench, theirs) == [SET_ASIDE, SET_ASIDE, PASSED, WAITS]
    assert states(bench, ours) == [PASSED, PASSED, PASSED]
    first = bench.records(theirs)[0]
    assert first.reviewed_by == ana
    assert first.reviewed_at is not None


def test_a_file_with_nothing_but_copies_is_done_afterwards(bench, ana):
    bench.process("ours.pdf", invoice_pdf(1, 2))
    theirs = bench.process("theirs.pdf", invoice_pdf(2, 1))
    reviews.decide_copies(bench.runtime, theirs, "rejected", user_id=ana)
    assert bench.document(theirs).status is DocumentStatus.COMPLETED


def test_it_can_be_taken_back(bench, files, ana):
    _, theirs = files
    reviews.decide_copies(bench.runtime, theirs, "rejected", user_id=ana)
    assert reviews.decide_copies(bench.runtime, theirs, "open", user_id=ana) == 2
    assert invoices.history(bench.runtime, bench.records(theirs)[0].id)[0].reason is None
    assert states(bench, theirs) == [WAITS, WAITS, PASSED, WAITS]
    assert bench.records(theirs)[0].reviewed_by is None


def test_what_people_have_decided_before_stays(bench, files, ana):
    _, theirs = files
    first = bench.records(theirs)[0]
    reviews.decide(bench.runtime, first.id, first.version, "approved", user_id=ana)
    assert reviews.decide_copies(bench.runtime, theirs, "rejected", user_id=ana) == 1
    assert states(bench, theirs)[0] is ReviewStatus.APPROVED


def test_it_is_one_line_in_the_history_of_the_file_and_one_step_for_each_invoice(bench, files, ana):
    _, theirs = files
    reviews.decide_copies(bench.runtime, theirs, "rejected", user_id=ana)
    event, user = library.events(bench.runtime, theirs)[-1]
    assert event.message == "Set aside 2 invoices that are in other files as well"
    assert user == "Ana"
    for record, steps in zip(bench.records(theirs), (1, 1, 0, 0), strict=True):
        history = invoices.history(bench.runtime, record.id)
        assert [(step.action, step.user) for step in history] == [("rejected", "Ana")] * steps


def test_nothing_happens_where_there_are_no_copies(bench, files, ana):
    ours, _ = files
    before = len(library.events(bench.runtime, ours))
    assert reviews.decide_copies(bench.runtime, ours, "rejected", user_id=ana) == 0
    assert len(library.events(bench.runtime, ours)) == before


def test_copies_that_were_set_aside_can_still_be_compared(bench, files, ana):
    ours, theirs = files
    reviews.decide_copies(bench.runtime, theirs, "rejected", user_id=ana)
    new = bench.records(theirs)[2]
    reviews.decide(bench.runtime, new.id, new.version, "rejected", user_id=ana)
    report = comparisons.compare(bench.runtime, "", [ours], [theirs])
    summary = comparisons.get(bench.runtime, report).summary
    # Its second copy still waits, so only that one counts.
    assert (summary["matched"], summary["left_only"], summary["right_only"]) == (2, 1, 1)


def test_a_copy_does_not_count_beside_its_original(bench, files, ana, tmp_path):
    ours, theirs = files
    booked = bench.process("ledger.xlsx", ledger(tmp_path, 1, 2, 3, 4))
    reviews.decide_copies(bench.runtime, theirs, "rejected", user_id=ana)
    report = comparisons.compare(bench.runtime, "", [ours, theirs], [booked])
    summary = comparisons.get(bench.runtime, report).summary
    # Only the invoice that the second file has twice is left over.
    assert (summary["matched"], summary["left_only"], summary["right_only"]) == (4, 1, 0)


def test_the_file_says_how_many_copies_it_has_and_of_what(bench, files, ana):
    ours, theirs = files
    assert library.document(bench.runtime, theirs).copies == Copies(2, 0, ours, "ours.pdf")
    reviews.decide_copies(bench.runtime, theirs, "rejected", user_id=ana)
    assert library.document(bench.runtime, theirs).copies == Copies(0, 2, ours, "ours.pdf")
    assert library.document(bench.runtime, ours).copies == Copies()


def test_no_file_is_named_if_the_originals_are_in_several(bench):
    bench.process("one.pdf", invoice_pdf(1))
    bench.process("two.pdf", invoice_pdf(2, 3))
    theirs = bench.process("theirs.pdf", invoice_pdf(1, 2, 3))
    assert library.document(bench.runtime, theirs).copies == Copies(3, 0)


def test_a_comparison_is_out_of_date_only_if_the_copies_no_longer_count_in_it(
    bench, files, ana, tmp_path
):
    ours, theirs = files
    booked = bench.process("ledger.xlsx", ledger(tmp_path, 1, 2, 3, 4))
    each_other = comparisons.compare(bench.runtime, "", [ours], [theirs])
    together = comparisons.compare(bench.runtime, "", [ours, theirs], [booked])
    reviews.decide_copies(bench.runtime, theirs, "rejected", user_id=ana)
    assert not comparisons.is_outdated(bench.runtime, each_other)
    assert comparisons.is_outdated(bench.runtime, together)


def test_when_the_original_is_deleted_its_copy_counts_again(bench, files, ana):
    """Otherwise the invoice would be lost, and nobody would notice."""
    ours, theirs = files
    reviews.decide_copies(bench.runtime, theirs, "rejected", user_id=ana)
    documents.delete(bench.runtime, ours)
    assert states(bench, theirs) == [PASSED, PASSED, PASSED, WAITS]
    event, user = library.events(bench.runtime, theirs)[-1]
    assert event.message == "Reopened 2 invoices, because ours.pdf was deleted"
    assert user is None
    [last, _] = invoices.history(bench.runtime, bench.records(theirs)[0].id)
    assert (last.action, last.user, last.reason) == ("open", None, "ours.pdf was deleted")


def test_only_one_copy_of_an_invoice_counts_again(bench, ana):
    ours = bench.process("ours.pdf", invoice_pdf(1))
    second = bench.process("second.pdf", invoice_pdf(1, 2))
    third = bench.process("third.pdf", invoice_pdf(1, 3))
    for copy in (second, third):
        reviews.decide_copies(bench.runtime, copy, "rejected", user_id=ana)
    waits = bench.process("fourth.pdf", invoice_pdf(1, 4))
    documents.delete(bench.runtime, ours)
    assert states(bench, second) == [PASSED, PASSED]
    assert states(bench, third) == [SET_ASIDE, PASSED]
    assert bench.records(third)[0].reviewed_by == ana
    assert states(bench, waits) == [WAITS, PASSED]
    assert bench.document(second).status is DocumentStatus.COMPLETED
    assert [event.message for event in bench.events(third)][-1].startswith("Set aside 1 invoice")


def test_an_invoice_that_was_set_aside_for_another_reason_stays_so(bench, ana):
    ours, theirs = bench.process("ours.pdf", invoice_pdf(1)), bench.process("b.pdf", invoice_pdf(2))
    [record] = bench.records(theirs)
    reviews.decide(bench.runtime, record.id, record.version, "rejected", user_id=ana)
    documents.delete(bench.runtime, ours)
    assert states(bench, theirs) == [SET_ASIDE]


def test_a_file_that_is_still_being_read_has_to_wait(bench, ana):
    document_id = bench.upload("theirs.pdf", invoice_pdf(1))
    with pytest.raises(Conflict) as refused:
        reviews.decide_copies(bench.runtime, document_id, "rejected", user_id=ana)
    assert refused.value.code == "still_processing"


def test_a_file_that_is_gone_says_so(bench, ana):
    with pytest.raises(NotFound):
        reviews.decide_copies(bench.runtime, ana, "rejected", user_id=ana)
