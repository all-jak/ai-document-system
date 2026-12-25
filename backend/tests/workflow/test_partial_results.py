"""When a part of the work on a file fails, the rest is there, and another try completes it."""

import pytest
import structlog
from pydantic_ai.exceptions import ModelAPIError, ModelRequestRejectedError
from sqlalchemy import select

from docintel.db.models import DocumentPage
from docintel.db.types import DocumentStatus
from docintel.extraction import invoices
from docintel.processing import extracting, steps
from docintel.services import documents, reviews
from tests.support import papers
from tests.support.ai import at, invoice_answer, item_at
from tests.support.files import invoice_pdf, text_pdf, workbook
from tests.support.papers import Paper

pytestmark = pytest.mark.services


class Stumbles:
    """Can't cope with the invoice that starts on one of the pages."""

    def __init__(self, page):
        self.page = page

    def __call__(self, asked):
        if asked.task == "invoice" and asked.pages[0] == self.page:
            raise ValueError("an answer that nobody has thought of")
        return papers.answer(asked)


def try_again(bench, document_id):
    documents.reprocess(bench.runtime, document_id, "failed")
    bench.run()


def test_one_invoice_that_fails_does_not_take_the_others_with_it(make_bench):
    model = Stumbles(page=3)
    bench = make_bench(model, max_attempts=2)
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2, 3, 4, 5))
    assert [record.first_page for record in bench.records(document_id)] == [1, 2, 4, 5]
    [issue] = bench.issues(document_id)
    assert (issue.code, issue.actual) == ("extraction_failed", "3")
    assert bench.document(document_id).status is DocumentStatus.NEEDS_REVIEW

    model.page = None
    try_again(bench, document_id)
    assert [record.first_page for record in bench.records(document_id)] == [1, 2, 3, 4, 5]
    assert bench.issues(document_id) == []


def test_what_a_provider_says_about_an_invoice_is_shown_with_it_and_not_logged(make_bench):
    words = {"error": {"message": "What is “Acme Ltd owes 512.30”?"}}
    refuse = ModelRequestRejectedError("stand-in", "no", body=words)
    bench = make_bench(lambda asked: refuse if asked.task == "invoice" else papers.answer(asked))
    with structlog.testing.capture_logs() as lines:
        document_id = bench.process("march.pdf", invoice_pdf(3))
    [issue] = bench.issues(document_id)
    assert "Acme Ltd owes 512.30" in issue.message
    assert "invoice_failed" in {line["event"] for line in lines}
    assert "512.30" not in str(lines)


def test_pages_without_an_invoice_are_neither_looked_at_again_nor_missed(make_bench):
    bench = make_bench(Stumbles(page=2), max_attempts=3)
    letter = ["Dear customer,", "our warehouse moves to Lisbon."]
    bill = ["INVOICE", "Invoice number: A-1", "Total: 10.00"]
    content = text_pdf(letter, bill, papers=[Paper(number="A-1", total="10.00")])
    document_id = bench.process("post.pdf", content)
    assert sorted(asked.pages for asked in bench.asked("invoice")) == [[1], [2], [2], [2]]
    [issue] = bench.issues(document_id)
    assert (issue.code, issue.actual) == ("extraction_failed", "2")


def test_a_page_that_failed_is_not_said_to_hold_no_invoice(make_bench):
    bench = make_bench(Stumbles(page=3), max_attempts=1)
    letter = ["Dear customer,", "our warehouse moves to Lisbon."]
    bills = [["INVOICE", f"Invoice number: {number}", "Total: 10.00"] for number in ("A-1", "A-2")]
    known = [Paper(number=number, total="10.00") for number in ("A-1", "A-2")]
    document_id = bench.process("post.pdf", text_pdf(letter, *bills, papers=known))
    messages = [event.message for event in bench.events(document_id)]
    assert "Found 1 invoice, none on page 1" in messages


def test_an_invoice_that_cannot_be_stored_does_not_take_the_others_with_it(make_bench, monkeypatch):
    bench = make_bench(max_attempts=2)
    create = extracting.new_record

    def with_an_odd_one(document_id, position, *rest, **options):
        record = create(document_id, position, *rest, **options)
        if position == 2:
            record.last_page = 10**12  # the column has no room for it
        return record

    monkeypatch.setattr(extracting, "new_record", with_an_odd_one)
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2, 3))
    assert [record.first_page for record in bench.records(document_id)] == [1, 3]
    [issue] = bench.issues(document_id)
    assert (issue.code, issue.actual) == ("extraction_failed", "2")


@pytest.mark.parametrize(
    ("error", "stored", "missing"),
    [
        (ValueError("an odd row"), [2, 3, 4, 5, 7, 8], "1 invoice"),
        (MemoryError(), [2, 3, 4, 5], "3 invoices"),
    ],
)
def test_a_list_that_was_read_in_part_is_completed(
    make_bench, ana, monkeypatch, error, stored, missing
):
    bench = make_bench(max_attempts=2)
    monkeypatch.setattr(extracting, "ROWS_PER_WRITE", 2)
    create = extracting.new_record

    def stumble(document_id, position, *rest, **options):
        if position == 6:
            raise error
        return create(document_id, position, *rest, **options)

    rows = [f"A-{n},2026-03-0{n},Acme Ltd,{n}.00" for n in range(1, 8)]
    content = "\n".join(["Invoice No,Date,Supplier,Total", *rows]).encode()
    with monkeypatch.context() as broken:
        broken.setattr(extracting, "new_record", stumble)
        document_id = bench.process("ledger.csv", content)
    assert [record.row for record in bench.records(document_id)] == stored
    [issue] = bench.issues(document_id)
    assert issue.code == "extraction_failed"
    assert issue.message.startswith(f"{missing} could not be extracted.")

    first = bench.records(document_id)[0]
    changes = {"supplier_name": "Acme Limited"}
    reviews.correct(bench.runtime, first.id, first.version, changes, user_id=ana)
    typed_in = reviews.add_by_hand(bench.runtime, document_id, first_page=1, user_id=ana)

    try_again(bench, document_id)
    records = bench.records(document_id)
    assert [record.row for record in records] == [2, 3, 4, 5, 6, 7, 8, None]
    assert (records[0].id, records[0].supplier_name) == (first.id, "Acme Limited")
    assert records[-1].id == typed_in
    assert "extraction_failed" not in {issue.code for issue in bench.issues(document_id)}


def test_a_sheet_that_can_only_be_read_later_is_still_extracted(make_bench, monkeypatch):
    bench = make_bench(max_attempts=2)
    read = steps.pages.read_page

    def stumble(page, *rest):
        if page.number == 2:
            raise ValueError("an odd sheet")
        return read(page, *rest)

    content = workbook(
        {
            "Ledger": [
                ["Invoice No", "Date", "Supplier", "Total"],
                ["A-1", "2026-03-01", "Acme Ltd", 10],
            ],
            "Bill": [["INVOICE"], ["Invoice number: B-7"], ["Total", 20]],
        },
        papers=[Paper(number="B-7", total="20")],
    )
    with monkeypatch.context() as broken:
        broken.setattr(steps.pages, "read_page", stumble)
        document_id = bench.process("book.xlsx", content)
    assert [record.invoice_number for record in bench.records(document_id)] == ["A-1"]

    try_again(bench, document_id)
    assert [record.invoice_number for record in bench.records(document_id)] == ["A-1", "B-7"]


# --- An invoice that is so long that it is read in parts --------------------------------


class PageByPage:
    """Reads an invoice with one line item on each of its three pages, unless it stumbles."""

    def __init__(self, stumbles_at=None, error=None):
        self.stumbles_at = stumbles_at
        self.error = error

    def __call__(self, asked):
        if asked.task == "pages":
            starts = [{"page": page, "number": None, "starts": page == 1} for page in asked.pages]
            return {"pages": starts}
        [page] = asked.pages
        if page == self.stumbles_at:
            raise self.error
        found = invoice_answer(line_items=[item_at(1, f"Item {page}", amount=f"{page}.00")])
        if page == 1:
            found["invoice_number"] = at(2, "A-1")
        if page == 3:
            found["total"] = at(2, "6.00")
        return found


@pytest.fixture
def long_invoice(monkeypatch):
    monkeypatch.setattr(invoices, "LINES_AT_ONCE", 3)
    second = ("Invoice number: A-1", "To be continued", "Total: 6.00")
    return text_pdf(
        *([f"Item {page}      {page}.00", line] for page, line in enumerate(second, start=1))
    )


def kept_parts(bench, document_id):
    kept = select(DocumentPage.number).where(
        DocumentPage.document_id == document_id, DocumentPage.invoice_part.is_not(None)
    )
    with bench.runtime.database.session() as session:
        return sorted(session.scalars(kept))


def test_the_next_attempt_reads_only_the_missing_parts_of_a_long_invoice(make_bench, long_invoice):
    class Hiccup(PageByPage):
        def __call__(self, asked):
            try:
                return super().__call__(asked)
            finally:
                if asked.pages == [2]:
                    self.stumbles_at = None

    model = Hiccup(stumbles_at=2, error=ModelAPIError("stand-in", "nobody there"))
    bench = make_bench(model, max_attempts=2, ai_requests_at_once=1)
    document_id = bench.process("long.pdf", long_invoice)

    [record] = bench.records(document_id)
    assert (record.invoice_number, record.total, record.last_page) == ("A-1", 6, 3)
    assert [asked.pages for asked in bench.asked("invoice")] == [[1], [2], [2], [3]]
    assert kept_parts(bench, document_id) == []  # the invoice is there now


def test_a_long_invoice_that_failed_goes_on_where_it_stopped(make_bench, long_invoice):
    model = PageByPage(stumbles_at=3, error=ValueError("an answer that nobody has thought of"))
    bench = make_bench(model, max_attempts=1, ai_requests_at_once=1)
    document_id = bench.process("long.pdf", long_invoice)
    assert bench.records(document_id) == []
    assert kept_parts(bench, document_id) == [1, 2]

    model.stumbles_at = None
    try_again(bench, document_id)
    [record] = bench.records(document_id)
    assert (record.invoice_number, record.total) == ("A-1", 6)
    assert [asked.pages for asked in bench.asked("invoice")] == [[1], [2], [3], [3]]


def test_starting_over_reads_every_part_of_a_long_invoice_again(make_bench, long_invoice):
    model = PageByPage(stumbles_at=3, error=ValueError("an answer that nobody has thought of"))
    bench = make_bench(model, max_attempts=1, ai_requests_at_once=1)
    document_id = bench.process("long.pdf", long_invoice)

    model.stumbles_at = None
    documents.reprocess(bench.runtime, document_id, "all")
    bench.run()
    assert [asked.pages for asked in bench.asked("invoice")][3:] == [[1], [2], [3]]


def test_what_was_kept_of_long_pages_without_an_invoice_is_removed_too(make_bench, long_invoice):
    def read(asked):
        if asked.task == "pages":
            return PageByPage()(asked)
        return invoice_answer(document_type="other")

    bench = make_bench(read)
    document_id = bench.process("contract.pdf", long_invoice)
    assert len(bench.asked("invoice")) == 3
    assert bench.records(document_id) == []
    assert kept_parts(bench, document_id) == []
