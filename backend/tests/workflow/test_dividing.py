"""Which pages of a file make up an invoice, and which rows of a sheet hold one."""

import pytest
from pydantic_ai.exceptions import ContentFilterError

from docintel.db.types import DocumentStatus, JobKind, JobStatus
from docintel.processing import planning
from docintel.services import documents
from tests.support import papers
from tests.support.files import invoice_pdf, text_pdf, workbook
from tests.support.papers import Paper

pytestmark = pytest.mark.services

BILLS = [["INVOICE", f"Invoice number: A-{n}", f"Total: {n}.00"] for n in range(1, 4)]
PAPERS = [Paper(number=f"A-{n}", total=f"{n}.00") for n in range(1, 4)]


def spans(bench, document_id):
    return [(record.first_page, record.last_page) for record in bench.records(document_id)]


def messages(bench, document_id):
    return [event.message for event in bench.events(document_id)]


def try_again(bench, document_id):
    documents.reprocess(bench.runtime, document_id, "failed")
    bench.run()


@pytest.mark.parametrize("blank", [0, 2])
def test_nobody_has_to_say_where_the_only_page_with_text_starts(bench, blank):
    document_id = bench.process("march.pdf", text_pdf(BILLS[0], *[[]] * blank, papers=PAPERS))
    assert spans(bench, document_id) == [(1, 1 + blank)]
    assert bench.jobs(document_id, JobKind.SPLIT) == []
    assert bench.asked("pages") == []


def test_blank_pages_belong_to_the_invoice_before_them(bench):
    document_id = bench.process("batch.pdf", text_pdf([], *BILLS[:2], [], BILLS[2], papers=PAPERS))
    assert spans(bench, document_id) == [(2, 2), (3, 4), (5, 5)]
    assert [asked.pages for asked in bench.asked("pages")] == [[2, 3, 5]]
    assert "Divided into 3 documents" in messages(bench, document_id)


def test_a_long_file_is_divided_twenty_pages_at_a_time(bench, monkeypatch):
    monkeypatch.setattr(planning, "QUESTIONS_PER_JOB", 2)
    document_id = bench.process("post.pdf", text_pdf(*[[f"Letter {n}"] for n in range(1, 46)]))
    # What a page goes on with can only be said by whoever sees the page before it.
    shown = sorted(asked.pages for asked in bench.asked("pages"))
    assert shown == [[*range(1, 21)], [*range(20, 41)], [*range(40, 46)]]
    assert len(bench.jobs(document_id, JobKind.SPLIT)) == 2


class Declines:
    """Doesn't want to divide some of the pages, until it has been changed."""

    page = 3

    def __call__(self, asked):
        if asked.task == "pages" and self.page in asked.pages:
            return ContentFilterError("refused")
        return papers.answer(asked)


def test_pages_that_were_not_divided_are_named_and_the_others_are_extracted(
    make_bench, monkeypatch
):
    monkeypatch.setattr(planning, "PAGES_AT_ONCE", 2)
    model = Declines()
    bench = make_bench(model)
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2, 3, 4, 5))
    assert spans(bench, document_id) == [(1, 1), (2, 2), (5, 5)]
    [issue] = bench.issues(document_id)
    assert (issue.code, issue.actual) == ("extraction_failed", "3–4")
    assert "The AI model declined to read this." in issue.message
    assert bench.document(document_id).status is DocumentStatus.NEEDS_REVIEW
    before = bench.records(document_id)

    try_again(bench, document_id)
    assert [record.id for record in bench.records(document_id)] == [one.id for one in before]

    model.page = None
    try_again(bench, document_id)
    assert spans(bench, document_id) == [(n, n) for n in range(1, 6)]
    assert {one.id for one in before} <= {record.id for record in bench.records(document_id)}
    assert bench.issues(document_id) == []


LEDGER = [
    ["Purchases in March"],
    ["Invoice No", "Date", "Supplier", "Total"],
    ["A-1", "2026-03-01", "Acme Ltd", 10],
    ["Total", None, None, 10],
    ["A-2", "2026-03-02", "Acme Ltd", 20],
    ["Total", None, None, 30],
]


def test_what_holds_no_invoice_in_a_workbook_is_told(bench):
    notes = {"Notes": [["Prepared by Ana"]], "Terms": [["30 days net"]]}
    document_id = bench.process("march.xlsx", workbook({"Ledger": LEDGER, **notes}))
    assert [record.row for record in bench.records(document_id)] == [3, 5]
    told = messages(bench, document_id)
    assert "Left out rows 4 and 6 of sheet Ledger, which hold no invoice" in told
    assert "No invoices on the sheets Notes and Terms" in told

    rows = "\n".join(["Invoice No,Date,Supplier,Total", "A-1,2026-03-01,Acme Ltd,10", "Total,,,10"])
    told = messages(bench, bench.process("ledger.csv", rows.encode()))
    assert "Left out row 3, which holds no invoice" in told
    assert [one for one in told if "sheet" in one] == []


def test_a_sheet_that_nobody_could_explain_is_named_and_the_others_are_extracted(make_bench):
    class NotThisOne:
        sheet = "Odd"

        def __call__(self, asked):
            if asked.task == "sheet" and f"“{self.sheet}”" in asked.text:
                return ContentFilterError("refused")
            return papers.answer(asked)

    model = NotThisOne()
    bench = make_bench(model)
    content = workbook({"Ledger": LEDGER, "Odd": [LEDGER[1], ["B-1", "2026-03-02", "B Ltd", 5]]})
    document_id = bench.process("march.xlsx", content)
    assert [record.invoice_number for record in bench.records(document_id)] == ["A-1", "A-2"]
    [issue] = [one for one in bench.issues(document_id) if one.code == "extraction_failed"]
    assert issue.message == (
        "Nothing could be extracted from sheet Odd. The AI model declined to read this."
    )
    [job] = bench.jobs(document_id, JobKind.SPLIT)
    assert job.status is JobStatus.FAILED

    model.sheet = None
    before = bench.asked("sheet")
    try_again(bench, document_id)
    assert [one.invoice_number for one in bench.records(document_id)] == ["A-1", "A-2", "B-1"]
    assert bench.issues(document_id) == []
    assert len(bench.asked("sheet")) == len(before) + 1
