from contextlib import contextmanager

import pytest
from sqlalchemy import event

from docintel.db.types import DocumentStatus, ReviewStatus
from docintel.services import checks, reviews
from tests.support.files import invoice_pdf, ledger, text_pdf
from tests.support.papers import Goods, Paper

pytestmark = pytest.mark.services


def codes(bench, document_id):
    return [issue.code for issue in bench.issues(document_id)]


def csv(*rows):
    return "\n".join(["Invoice No,Date,Supplier,Total", *rows, ""]).encode()


@contextmanager
def counted_rows(database):
    """How many rows the database hands over."""
    counts = []

    def count(connection, cursor, *_):
        counts.append(max(cursor.rowcount, 0))

    event.listen(database.engine, "after_cursor_execute", count)
    try:
        yield counts
    finally:
        event.remove(database.engine, "after_cursor_execute", count)


@pytest.mark.parametrize("finished_first", ["earlier", "later"])
def test_the_copy_uploaded_later_is_reported_whatever_finishes_first(bench, finished_first):
    first = bench.upload("march.pdf", invoice_pdf(3))
    second = bench.upload("march again.pdf", invoice_pdf(3) + b"\n%")
    if finished_first == "later":
        postponed = bench.queue.waiting.popleft()
        bench.run()
        bench.queue.waiting.append(postponed)
        assert bench.document(first).status is DocumentStatus.QUEUED
        assert bench.document(second).status is DocumentStatus.COMPLETED
    bench.run()
    assert codes(bench, first) == []
    assert bench.document(first).status is DocumentStatus.COMPLETED
    [issue] = bench.issues(second)
    assert issue.code == "duplicate_invoice"
    assert "march.pdf" in issue.message
    assert issue.related_record_id == bench.records(first)[0].id
    assert bench.records(second)[0].review_status is ReviewStatus.NEEDS_REVIEW
    assert bench.document(second).status is DocumentStatus.NEEDS_REVIEW


def test_a_repeated_invoice_inside_one_file_is_reported_once(bench):
    document_id = bench.process("batch.pdf", invoice_pdf(3, 4, 3))
    [issue] = bench.issues(document_id)
    assert issue.code == "duplicate_invoice"
    assert "batch.pdf, page 1" in issue.message
    assert issue.record_id == bench.records(document_id)[2].id


def test_an_invoice_and_its_row_in_a_ledger_are_not_duplicates(bench, tmp_path):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    ledger_id = bench.process("ledger.xlsx", ledger(tmp_path, 3, 4))
    assert codes(bench, document_id) == codes(bench, ledger_id) == []


def test_a_number_that_occurs_twice_in_one_ledger_is_reported(bench):
    rows = csv(
        "A-1,2026-03-01,Acme Ltd,10.00",
        "A-2,2026-03-02,Acme Ltd,20.00",
        "A-1,2026-03-01,Acme Ltd,10.00",
    )
    document_id = bench.process("ledger.csv", rows)
    [issue] = bench.issues(document_id)
    assert issue.code == "duplicate_invoice"
    assert "ledger.csv, row 2" in issue.message
    assert issue.record_id == bench.records(document_id)[2].id


def test_many_copies_give_one_message_each(bench):
    ids = [bench.process(f"copy {n}.pdf", invoice_pdf(3) + b"\n%" * n) for n in range(4)]
    assert [len(bench.issues(document_id)) for document_id in ids] == [0, 1, 1, 1]
    assert all("copy 0.pdf" in bench.issues(document_id)[0].message for document_id in ids[1:])


def test_two_receipts_without_numbers_from_one_shop_can_be_different(bench):
    def receipt(day):
        lines = ["RECEIPT", "Corner Cafe", day, "Coffee 3.00", "Total 3.00"]
        goods = (Goods("Coffee", "3.00"),)
        paper = Paper(supplier="Corner Cafe", day=day, items=goods, total="3.00", kind="receipt")
        return text_pdf(lines, papers=[paper])

    bench.process("one.pdf", receipt("2026-03-01"))
    second = bench.process("two.pdf", receipt("2026-03-02"))
    assert len(bench.records(second)) == 1
    assert "duplicate_invoice" not in codes(bench, second)
    assert "possible_duplicate" not in codes(bench, second)


def test_the_first_copy_is_named_however_its_supplier_is_spelled(bench):
    rows = csv(
        "7,2026-03-01,Zenith GmbH,10.00",
        "7,2026-03-02,Acme Limited,20.00",
        "7,2026-03-02,ACME LTD,20.00",
        "7,2026-03-03,Acme Ltd,30.00",
    )
    document_id = bench.process("ledger.csv", rows)
    issues = bench.issues(document_id)
    records = bench.records(document_id)
    assert [issue.record_id for issue in issues] == [records[2].id, records[3].id]
    assert all("ledger.csv, row 3" in issue.message for issue in issues)


def test_a_correction_can_turn_a_later_row_of_the_same_file_into_a_copy(bench, ana):
    rows = csv("A-1,2026-03-01,Acme Ltd,10.00", "A-2,2026-03-02,Acme Ltd,20.00")
    document_id = bench.process("ledger.csv", rows)
    first, second = bench.records(document_id)
    changes = {"invoice_number": "A-2"}
    reviews.correct(bench.runtime, first.id, first.version, changes, user_id=ana)
    [issue] = bench.issues(document_id)
    assert (issue.code, issue.record_id) == ("duplicate_invoice", second.id)
    assert bench.records(document_id)[1].review_status is ReviewStatus.NEEDS_REVIEW


def test_a_copy_in_the_same_file_follows_what_is_decided_about_the_first(bench, ana):
    document_id = bench.process("batch.pdf", invoice_pdf(3, 3))
    first, copy = bench.records(document_id)
    reviews.decide(bench.runtime, first.id, first.version, "rejected", user_id=ana)
    assert codes(bench, document_id) == []

    first = bench.records(document_id)[0]
    reviews.decide(bench.runtime, first.id, first.version, "open", user_id=ana)
    [issue] = bench.issues(document_id)
    assert (issue.code, issue.record_id) == ("duplicate_invoice", copy.id)


def test_a_list_with_the_same_number_in_every_row_is_not_compared_row_by_row(bench, database):
    size = 200
    document_id = bench.process("ledger.csv", csv(*["7,2026-03-01,Acme Ltd,10.00"] * size))
    ids = [record.id for record in bench.records(document_id)]
    with database.session() as session, session.begin(), counted_rows(database) as counts:
        checks.check(session, ids)
    assert codes(bench, document_id) == ["duplicate_invoice"] * (size - 1)
    assert sum(counts) < 10 * size
