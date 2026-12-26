import io
from decimal import Decimal
from hashlib import sha256

import pytest
from evaluation.synthetic import make_spec, render

from docintel.db.models import Document
from docintel.db.types import DocumentStatus, JobKind, JobStatus, ReviewStatus
from docintel.domain.validation import Severity
from docintel.services import checks, library
from tests.support.files import invoice_pdf, ledger, text_pdf, with_damaged_page, workbook
from tests.support.papers import Goods, Paper, know, paper_of

pytestmark = pytest.mark.services


def test_an_uploaded_pdf_becomes_a_checked_record(bench):
    spec = make_spec(3, "classic")
    document_id = bench.process("march.pdf", invoice_pdf(3))

    document = bench.document(document_id)
    assert document.status is DocumentStatus.COMPLETED
    assert (document.page_count, document.pages_done, document.pages_failed) == (1, 1, 0)
    assert document.stage is None
    assert document.started_at <= document.finished_at <= document.indexed_at

    [record] = bench.records(document_id)
    assert record.review_status is ReviewStatus.PASSED
    assert record.invoice_number == spec.number
    assert record.invoice_date == spec.issued
    assert record.supplier_name == spec.supplier.name
    assert (record.subtotal, record.tax, record.total) == (spec.subtotal, spec.tax, spec.total)
    assert record.fields["total"]["evidence"]["page"] == 1
    assert record.model == "stand-in"
    assert {job.status for job in bench.jobs(document_id)} == {JobStatus.DONE}


def test_a_long_pdf_is_read_in_batches_and_split_into_its_invoices(make_bench):
    bench = make_bench(pages_per_job=2, invoices_per_job=2)
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2, 3, 4, 5))

    assert [job.payload["pages"] for job in bench.jobs(document_id, JobKind.READ)] == [
        [1, 2],
        [3, 4],
        [5],
    ]
    assert len(bench.jobs(document_id, JobKind.EXTRACT)) == 3
    records = bench.records(document_id)
    assert [record.first_page for record in records] == [1, 2, 3, 4, 5]
    assert [record.invoice_number for record in records] == [
        make_spec(seed, "classic").number for seed in (1, 2, 3, 4, 5)
    ]
    document = bench.document(document_id)
    assert (document.invoices_expected, document.invoices_done) == (5, 5)


def test_an_invoice_over_several_pages_is_one_record(bench):
    document_id = bench.process("long.pdf", invoice_pdf(1, lines=60))
    [record] = bench.records(document_id)
    assert record.first_page == 1
    assert record.last_page == bench.document(document_id).page_count > 1


@pytest.mark.parametrize("name", ["ledger.xlsx", "ledger.xls", "ledger.csv"])
def test_a_ledger_gives_one_record_per_row(bench, tmp_path, name):
    document_id = bench.process(name, ledger(tmp_path, 1, 2, 3, name=name))
    records = bench.records(document_id)
    specs = [make_spec(seed, "classic") for seed in (1, 2, 3)]
    assert [record.invoice_number for record in records] == [spec.number for spec in specs]
    assert [record.total for record in records] == [spec.total for spec in specs]
    assert {record.document_type for record in records} == {"ledger_entry"}
    assert bench.document(document_id).status is DocumentStatus.COMPLETED


@pytest.mark.parametrize("column", ["Invoice No", "Supplier"])
def test_a_long_text_in_the_wrong_column_does_not_lose_the_other_rows(bench, column):
    rows = [
        {"Invoice No": f"A-{n}", "Date": "2026-03-01", "Supplier": "Acme Ltd", "Total": 10 * n}
        for n in range(1, 4)
    ]
    rows[1][column] = "".join(f"{sha256(bytes([n])).hexdigest()} " for n in range(100))
    content = workbook({"Ledger": [list(rows[0]), *(list(row.values()) for row in rows)]})
    records = bench.records(bench.process("ledger.xlsx", content))
    assert [record.total for record in records] == [10, 20, 30]


def test_a_workbook_can_hold_a_ledger_and_a_printed_invoice(bench):
    content = workbook(
        {
            "Ledger": [
                ["Invoice No", "Date", "Supplier", "Total"],
                ["A-1001", "2026-03-01", "Acme Ltd", 120.5],
                ["A-1002", "2026-03-02", "Acme Ltd", 80],
            ],
            "Invoice": [
                ["Borealis GmbH", None, "INVOICE"],
                [None, None, "Invoice number", "B-77"],
                [None, None, "Invoice date", "2026-04-05"],
                [],
                ["Description", "Qty", "Unit price", "Amount"],
                ["Desk", 2, 100, 200],
                [None, None, "Subtotal", 200],
                [None, None, "Tax", 20],
                [None, None, "Total", 220],
            ],
            "Notes": [["Prepared by accounts payable"]],
        },
        papers=[
            Paper(
                number="B-77",
                supplier="Borealis GmbH",
                day="2026-04-05",
                items=(Goods("Desk", "200", "2", "100"),),
                subtotal="200",
                taxes=(("20", None),),
                total="220",
            )
        ],
    )
    records = bench.records(bench.process("mixed.xlsx", content))
    assert [(r.document_type, r.invoice_number, r.total) for r in records] == [
        ("ledger_entry", "A-1001", Decimal("120.5")),
        ("ledger_entry", "A-1002", Decimal("80")),
        ("invoice", "B-77", Decimal("220")),
    ]


def test_a_damaged_page_does_not_lose_the_others(bench):
    document_id = bench.process("scan.pdf", with_damaged_page(invoice_pdf(1, 2, 3), 2))
    document = bench.document(document_id)
    assert document.status is DocumentStatus.NEEDS_REVIEW
    assert (document.pages_done, document.pages_failed) == (3, 1)
    assert [record.first_page for record in bench.records(document_id)] == [1, 3]
    [issue] = [issue for issue in bench.issues(document_id) if issue.record_id is None]
    assert issue.code == "unreadable_pages"
    assert "Page 2" in issue.message


def test_pages_that_were_hard_to_read_are_named(bench):
    document_id = bench.process("march.pdf", invoice_pdf(3, 4, 5))
    with bench.runtime.database.session() as session, session.begin():
        document = session.get_one(Document, document_id)
        scans = {1: (0.95, ["low_contrast"]), 2: (0.99, ["blurry"]), 3: (0.9, [])}
        for page in bench.pages(document_id):
            page.ocr_confidence, page.warnings = scans[page.number]
            session.merge(page)
        checks.check_document(session, document)
    [issue] = bench.issues(document_id)
    assert (issue.code, issue.severity) == ("poor_scan", Severity.INFO)
    assert issue.message == (
        "Pages 1 and 3 were hard to read. Compare what was found with the pages."
    )


def test_pages_on_which_nothing_could_be_made_out_need_a_person(bench):
    document_id = bench.process("march.pdf", invoice_pdf(3, 4, 5))
    with bench.runtime.database.session() as session, session.begin():
        document = session.get_one(Document, document_id)
        for page in bench.pages(document_id):
            page.ocr_confidence = 0.99 if page.number == 2 else 0.4
            page.warnings = [] if page.number == 2 else ["blurry", "illegible"]
            session.merge(page)
        checks.check_document(session, document)
        checks.settle(session, document)
    [issue] = bench.issues(document_id)
    assert (issue.code, issue.severity) == ("illegible_pages", Severity.WARNING)
    assert issue.message == (
        "Pages 1 and 3 have something on them, but no text could be made out. "
        "Look at the pages. If there is an invoice on them, upload a better scan."
    )
    assert bench.document(document_id).status is DocumentStatus.NEEDS_REVIEW


@pytest.mark.ocr
def test_the_ai_model_sees_scanned_pages_as_pictures_too(bench):
    specs = [make_spec(seed, "classic") for seed in (1, 2)]
    know(*map(paper_of, specs))
    first, second = render(specs, dpi=150)
    scan = io.BytesIO()
    first.save(scan, "PDF", save_all=True, append_images=[second], resolution=150)
    records = bench.records(bench.process("scan.pdf", scan.getvalue()))
    assert [record.invoice_number for record in records] == [spec.number for spec in specs]
    shown = sorted(bench.asked("invoice"), key=lambda asked: asked.pages)
    assert [asked.pages for asked in shown] == [[1], [2]]
    assert [[picture[:2] for picture in asked.pictures] for asked in shown] == [[b"\xff\xd8"]] * 2
    assert shown[0].pictures != shown[1].pictures


def test_a_document_without_an_invoice_says_so(bench):
    letter = text_pdf(["Dear customer,", "our office is closed on Friday.", "Kind regards"])
    document_id = bench.process("letter.pdf", letter)
    assert bench.records(document_id) == []
    [issue] = bench.issues(document_id)
    assert issue.code == "no_invoice_found"
    assert bench.document(document_id).status is DocumentStatus.NEEDS_REVIEW


def test_an_empty_page_ends_like_any_other_document(bench):
    document_id = bench.process("blank.pdf", text_pdf([]))
    document = bench.document(document_id)
    assert document.status is DocumentStatus.NEEDS_REVIEW
    [issue] = bench.issues(document_id)
    assert issue.message == "No invoice was found in this document."
    assert document.started_at <= document.finished_at <= document.indexed_at


def test_a_protected_pdf_fails_at_once_with_a_reason(bench):
    document_id = bench.process("secret.pdf", text_pdf(["INVOICE"], encrypt="1234"))
    document = bench.document(document_id)
    assert document.status is DocumentStatus.FAILED
    assert document.error_code == "password_protected"
    assert "password" in document.error_message
    [job] = bench.jobs(document_id)
    assert (job.kind, job.status, job.attempt) == (JobKind.INSPECT, JobStatus.FAILED, 1)


def test_a_document_fails_when_none_of_its_pages_can_be_read(bench):
    document_id = bench.process("broken.pdf", with_damaged_page(invoice_pdf(1), 1))
    document = bench.document(document_id)
    assert document.status is DocumentStatus.FAILED
    assert document.error_code == "unreadable"
    # Otherwise nobody who looks for failed steps would find it.
    [_, reading] = bench.jobs(document_id)
    assert (reading.kind, reading.status) == (JobKind.READ, JobStatus.FAILED)
    assert reading.error_message == document.error_message


def test_a_document_with_too_many_pages_is_refused(make_bench):
    bench = make_bench(max_pages=2)
    document = bench.document(bench.process("huge.pdf", invoice_pdf(1, 2, 3)))
    assert document.status is DocumentStatus.FAILED
    assert document.error_code == "too_many_pages"


def test_wrong_arithmetic_needs_a_person(bench):
    document_id = bench.process("wrong.pdf", invoice_pdf(3, fault="total"))
    [record] = bench.records(document_id)
    assert record.review_status is ReviewStatus.NEEDS_REVIEW
    assert "total_mismatch" in {issue.code for issue in bench.issues(document_id)}
    assert bench.document(document_id).status is DocumentStatus.NEEDS_REVIEW


def test_no_invoice_waits_for_a_person_before_its_file_is_done(make_bench):
    bench = make_bench(invoices_per_job=1)
    document_id = bench.upload("two.pdf", invoice_pdf(1, 2))
    while not bench.records(document_id):
        bench.step()
    listed = library.document(bench.runtime, document_id)
    assert (listed.records, listed.waiting) == (1, 0)


def test_progress_is_announced_from_upload_to_finish(make_bench):
    bench = make_bench(pages_per_job=1)
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2, 3))
    messages = [m for m in bench.live.messages if m["id"] == str(document_id)]
    assert messages[0]["status"] == "queued"
    assert messages[-1]["status"] == "completed"
    done = [message["pages_done"] for message in messages]
    assert done == sorted(done)
    assert {0, 1, 2, 3} <= set(done)


def test_small_documents_go_before_large_ones(make_bench):
    bench = make_bench(pages_per_job=20)
    bench.process("small.pdf", invoice_pdf(1))
    small = [priority for kind, priority, _ in bench.queue.sent if kind is JobKind.READ]
    bench.queue.sent.clear()
    bench.process("large.pdf", text_pdf(*[[f"Page {n} of a long letter"] for n in range(1, 41)]))
    large = [priority for kind, priority, _ in bench.queue.sent if kind is JobKind.READ]
    assert max(small) < min(large)


def test_every_step_is_kept_in_the_history(bench):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    events = bench.events(document_id)
    assert [event.stage for event in events][:2] == ["upload", "inspect"]
    assert [event.stage for event in events][-1] == "index"
    messages = [event.message for event in events]
    assert "Opened, 1 page" in messages
    assert "Read 1 page" in messages


def test_the_history_names_the_pages_without_an_invoice(bench):
    letter = ["Dear customer,", "our warehouse moves to Lisbon."]
    bill = ["INVOICE", "Invoice number: A-1", "Total: 10.00"]
    content = text_pdf(letter, letter, bill, papers=[Paper(number="A-1", total="10.00")])
    messages = [event.message for event in bench.events(bench.process("post.pdf", content))]
    assert "Found 1 invoice, none on pages 1–2" in messages


def test_the_history_of_a_workbook_speaks_of_sheets_and_rows(bench):
    rows = [[f"INV-{number}", "Acme Ltd", number + 0.5] for number in range(249)]
    sheets = {
        "Ledger": [["Invoice No", "Supplier", "Total"], *rows],
        "Notes": [["Prepared by accounts payable"]],
    }
    document_id = bench.process("long.xlsx", workbook(sheets))
    messages = [event.message for event in bench.events(document_id)]
    assert "Opened" in messages
    assert "Read 2 sheets with 251 rows" in messages
    assert not [message for message in messages if "page" in message]


def test_an_invoice_in_a_workbook_knows_its_sheet_and_row(bench):
    head = ["Invoice No", "Date", "Supplier", "Total"]
    sheets = {
        "March": [
            ["Purchases in March"],
            [],
            head,
            ["A-1", "2026-03-01", "Acme Ltd", 10],
            ["A-2", "2026-03-02", "Acme Ltd", 20],
        ],
        "April": [head, ["A-3", "2026-04-01", "Acme Ltd", 30]],
        "Form": [
            ["INVOICE"],
            ["Acme Ltd"],
            ["Invoice number", "A-9"],
            ["Invoice date", "2026-04-04"],
            ["Total", 12.5],
        ],
    }
    form = Paper(number="A-9", supplier="Acme Ltd", day="2026-04-04", total="12.50")
    document_id = bench.process("book.xlsx", workbook(sheets, papers=[form]))
    places = [(record.sheet, record.row) for record in bench.records(document_id)]
    assert places == [("March", 4), ("March", 5), ("April", 2), ("Form", None)]


def test_a_csv_file_has_rows_but_no_sheets(bench):
    rows = b"Invoice No,Date,Supplier,Total\nA-1,2026-03-01,Acme Ltd,10\n"
    document_id = bench.process("ledger.csv", rows)
    [record] = bench.records(document_id)
    assert (record.sheet, record.row) == (None, 2)
    assert "Read 2 rows" in [event.message for event in bench.events(document_id)]
