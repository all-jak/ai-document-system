from pathlib import Path

import pytest
from pydantic_ai.exceptions import ContentFilterError
from sqlalchemy import update

from docintel.db.models import Document, Record
from docintel.db.types import DocumentStatus, JobKind, JobStatus, ReviewStatus
from docintel.services import documents, reviews
from docintel.services.errors import Conflict
from tests.support import papers
from tests.support.files import invoice_pdf, ledger, with_damaged_page

pytestmark = pytest.mark.services


def stored_file(bench, document_id) -> Path:
    return bench.runtime.settings.storage_dir / bench.document(document_id).storage_key


def approve(bench, record):
    with bench.runtime.database.session() as session, session.begin():
        session.execute(
            update(Record).where(Record.id == record.id).values(review_status=ReviewStatus.APPROVED)
        )


def test_only_the_failed_pages_are_read_again(bench):
    good = invoice_pdf(1, 2, 3)
    document_id = bench.process("scan.pdf", with_damaged_page(good, 2))
    before = bench.records(document_id)
    approve(bench, before[0])
    stored_file(bench, document_id).write_bytes(good)  # as if the page could be read this time

    documents.reprocess(bench.runtime, document_id, "failed")
    assert bench.document(document_id).status is DocumentStatus.QUEUED
    bench.run()

    document = bench.document(document_id)
    assert (document.run, document.pages_done, document.pages_failed) == (2, 3, 0)
    after = bench.records(document_id)
    assert [record.first_page for record in after] == [1, 2, 3]
    assert [after[0].id, after[2].id] == [record.id for record in before]
    assert after[0].review_status is ReviewStatus.APPROVED
    assert [i.code for i in bench.issues(document_id) if i.record_id is None] == []
    second_run = [job for job in bench.jobs(document_id, JobKind.READ) if job.run == 2]
    assert [job.payload["pages"] for job in second_run] == [[2]]
    # Without the second page, nobody could say what the third one goes on with.
    assert [asked.pages for asked in bench.asked("pages")] == [[1, 3], [1, 2, 3]]


def test_a_page_that_joins_its_neighbours_replaces_their_record(bench):
    good = invoice_pdf(1, lines=60)
    document_id = bench.process("long.pdf", with_damaged_page(good, 2))
    pages = bench.document(document_id).page_count
    stored_file(bench, document_id).write_bytes(good)
    documents.reprocess(bench.runtime, document_id, "failed")
    bench.run()
    [record] = bench.records(document_id)
    assert (record.first_page, record.last_page) == (1, pages)
    assert len({page.number for page in bench.pages(document_id)}) == pages


def about_the_file(bench, document_id):
    return [issue for issue in bench.issues(document_id) if issue.record_id is None]


def try_again(bench, document_id, content=None):
    """With other content, it is as if the page could be read this time."""
    if content:
        stored_file(bench, document_id).write_bytes(content)
    documents.reprocess(bench.runtime, document_id, "failed")
    bench.run()


def test_an_invoice_that_was_typed_in_survives_another_try(bench, ana):
    good = invoice_pdf(1, 2, 3)
    document_id = bench.process("scan.pdf", with_damaged_page(good, 2))
    typed_in = reviews.add_by_hand(bench.runtime, document_id, first_page=2, user_id=ana)
    reviews.correct(bench.runtime, typed_in, 1, {"invoice_number": "B-1"}, user_id=ana)
    before = [(record.id, record.version) for record in bench.records(document_id)]
    assert len(before) == 3

    try_again(bench, document_id)  # the page fails again
    assert [(record.id, record.version) for record in bench.records(document_id)] == before
    assert [issue.code for issue in about_the_file(bench, document_id)] == ["unreadable_pages"]

    try_again(bench, document_id, good)
    assert [(record.id, record.version) for record in bench.records(document_id)] == before
    document = bench.document(document_id)
    assert (document.invoices_expected, document.invoices_done) == (3, 3)
    [issue] = about_the_file(bench, document_id)
    assert (issue.code, issue.actual) == ("read_later", "2")
    assert document.status is DocumentStatus.NEEDS_REVIEW


def test_a_second_invoice_on_a_page_survives_another_try(bench, ana):
    good = invoice_pdf(1, 2, 3)
    document_id = bench.process("scan.pdf", with_damaged_page(good, 2))
    beside = reviews.add_by_hand(bench.runtime, document_id, first_page=3, user_id=ana)
    kept = [record.id for record in bench.records(document_id)]
    try_again(bench, document_id, good)
    records = bench.records(document_id)
    assert [record.first_page for record in records] == [1, 2, 3, 3]
    assert [record.id for record in records if record.id in kept] == kept
    assert records[-1].id == beside


@pytest.mark.parametrize(
    ("done", "lines"),
    # The damaged page is the second one of three, or the last one.
    [("corrected", 100), ("approved", 100), ("rejected", 100), ("approved", 60)],
)
def test_an_invoice_that_somebody_worked_on_is_not_extracted_again(bench, ana, done, lines):
    good = invoice_pdf(1, lines=lines)
    document_id = bench.process("long.pdf", with_damaged_page(good, 2))
    [record] = bench.records(document_id)
    if done == "corrected":
        changes = {"customer_name": "Globex"}
        reviews.correct(bench.runtime, record.id, record.version, changes, user_id=ana)
    else:
        reviews.decide(bench.runtime, record.id, record.version, done, user_id=ana)
    [before] = bench.records(document_id)

    try_again(bench, document_id)
    [after] = bench.records(document_id)
    assert (after.id, after.version) == (before.id, before.version)

    try_again(bench, document_id, good)
    [after] = bench.records(document_id)
    assert (after.id, after.version) == (before.id, before.version)
    [issue] = about_the_file(bench, document_id)
    assert issue.message == (
        "Page 2 could be read this time, but its invoice was left as it is, "
        "because somebody had worked on it. Compare it with the page."
    )


def test_what_is_worked_on_after_the_page_was_read_is_up_to_date(bench, ana):
    good = invoice_pdf(1, 2, 3)
    document_id = bench.process("scan.pdf", with_damaged_page(good, 2))
    typed_in = reviews.add_by_hand(bench.runtime, document_id, first_page=2, user_id=ana)
    try_again(bench, document_id, good)
    reviews.correct(bench.runtime, typed_in, 1, {"invoice_number": "B-1"}, user_id=ana)
    try_again(bench, document_id)
    assert about_the_file(bench, document_id) == []


def test_starting_over_replaces_everything(bench):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    before = bench.records(document_id)
    documents.reprocess(bench.runtime, document_id, "all")
    bench.run()
    after = bench.records(document_id)
    assert len(after) == 1
    assert after[0].id != before[0].id
    assert after[0].total == before[0].total
    assert bench.document(document_id).status is DocumentStatus.COMPLETED


def test_starting_over_does_not_silently_discard_what_people_did(bench):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    approve(bench, bench.records(document_id)[0])
    with pytest.raises(Conflict) as caught:
        documents.reprocess(bench.runtime, document_id, "all")
    assert caught.value.code == "reviewed_records"
    documents.reprocess(bench.runtime, document_id, "all", discard_reviews=True)
    bench.run()
    assert bench.records(document_id)[0].review_status is ReviewStatus.PASSED


def test_a_document_in_progress_is_not_started_again(bench):
    document_id = bench.upload("march.pdf", invoice_pdf(3))
    with pytest.raises(Conflict) as caught:
        documents.reprocess(bench.runtime, document_id, "all")
    assert caught.value.code == "still_processing"


def test_a_failed_document_can_be_tried_again(bench):
    document_id = bench.upload("march.pdf", invoice_pdf(3))
    path = stored_file(bench, document_id)
    content = path.read_bytes()
    path.unlink()
    bench.run()
    assert bench.document(document_id).error_code == "file_missing"

    path.write_bytes(content)
    documents.reprocess(bench.runtime, document_id, "failed")
    bench.run()
    document = bench.document(document_id)
    assert document.status is DocumentStatus.COMPLETED
    assert document.error_code is None
    assert document.error_message is None


def test_everything_that_has_failed_is_tried_again_at_once(bench):
    broken = [bench.process(f"{n}.pdf", b"%PDF-1.7\nonly by its name, " + b"x" * n) for n in (1, 2)]
    fine = bench.process("march.pdf", invoice_pdf(3))
    assert documents.retry_all(bench.runtime) == (2, 0)
    assert {bench.document(one).status for one in broken} == {DocumentStatus.QUEUED}
    assert bench.document(fine).status is DocumentStatus.COMPLETED
    assert documents.retry_all(bench.runtime) == (0, 0)


def test_many_failures_are_tried_again_in_parts_and_the_oldest_first(bench, monkeypatch):
    monkeypatch.setattr(documents, "RETRIED_AT_ONCE", 1)
    first, second = (
        bench.process(f"{n}.pdf", b"%PDF-1.7\nonly by its name, " + b"x" * n) for n in (1, 2)
    )
    assert documents.retry_all(bench.runtime) == (1, 1)
    assert bench.document(first).status is DocumentStatus.QUEUED
    assert bench.document(second).status is DocumentStatus.FAILED


class Declines:
    """Doesn't want to read one of the invoices, until it has been changed."""

    page = 2

    def __call__(self, asked):
        if asked.task == "invoice" and self.page in asked.pages:
            return ContentFilterError("refused")
        return papers.answer(asked)


def test_only_invoices_that_could_not_be_extracted_are_extracted_again(make_bench):
    model = Declines()
    bench = make_bench(model)
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2, 3))
    [issue] = bench.issues(document_id)
    assert (issue.code, issue.actual) == ("extraction_failed", "2")
    assert "The AI model declined to read this." in issue.message
    before = bench.records(document_id)

    model.page = None
    asked = len(bench.model.asked)
    documents.reprocess(bench.runtime, document_id, "failed")
    bench.run()
    after = bench.records(document_id)
    assert [record.first_page for record in after] == [1, 2, 3]
    assert [after[0].id, after[2].id] == [record.id for record in before]
    assert [question.pages for question in bench.model.asked[asked:]] == [[2]]
    assert not [job for job in bench.jobs(document_id, JobKind.READ) if job.run == 2]


def test_a_workbook_that_was_read_is_not_extracted_again(bench, tmp_path):
    document_id = bench.process("ledger.xlsx", ledger(tmp_path, 1, 2))
    before = [record.id for record in bench.records(document_id)]
    documents.reprocess(bench.runtime, document_id, "failed")
    bench.run()
    assert [record.id for record in bench.records(document_id)] == before


def test_jobs_of_an_earlier_run_are_cancelled(bench):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    with bench.runtime.database.session() as session, session.begin():
        session.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(status=DocumentStatus.FAILED, page_count=None)
        )
    documents.reprocess(bench.runtime, document_id, "all")
    bench.run()
    assert {job.status for job in bench.jobs(document_id)} == {JobStatus.DONE}


def test_deleting_the_first_copy_clears_the_second(bench):
    first = bench.process("march.pdf", invoice_pdf(3))
    second = bench.process("copy.pdf", invoice_pdf(3) + b"\n%")
    assert bench.document(second).status is DocumentStatus.NEEDS_REVIEW
    path = stored_file(bench, first)
    documents.delete(bench.runtime, first)
    assert not path.exists()
    assert bench.issues(second) == []
    assert bench.records(second)[0].review_status is ReviewStatus.PASSED
    assert bench.document(second).status is DocumentStatus.COMPLETED


def test_a_file_that_could_not_be_removed_goes_with_the_next_clean_up(bench, monkeypatch):
    def unreachable(key):
        raise ConnectionError("the storage does not answer")

    document_id = bench.process("march.pdf", invoice_pdf(3))
    path = stored_file(bench, document_id)
    with monkeypatch.context() as patched:
        patched.setattr(bench.runtime.storage, "delete", unreachable)
        documents.delete(bench.runtime, document_id)
        bench.runner.clean_up()
    assert path.exists()
    assert bench.live.messages[-1] == {"id": str(document_id), "status": "deleted"}

    bench.runner.clean_up()
    assert not path.exists()


def test_a_document_deleted_while_it_is_processed_stops_quietly(bench):
    document_id = bench.upload("march.pdf", invoice_pdf(3))
    bench.step()
    documents.delete(bench.runtime, document_id)
    bench.run()
    assert bench.jobs(document_id) == []
