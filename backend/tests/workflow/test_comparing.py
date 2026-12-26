import csv
import io
from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from evaluation.synthetic import make_spec

from docintel.db.models import Reconciliation
from docintel.domain.reconcile import PairStatus
from docintel.services import comparisons, documents, reviews
from docintel.services.errors import Conflict, Invalid, NotFound
from tests.support.files import invoice_pdf, ledger, specs_pdf, text_pdf, workbook
from tests.support.papers import Paper

pytestmark = pytest.mark.services


def compare(bench, left, right, **options):
    return comparisons.compare(bench.runtime, "March", left, right, **options)


def statuses(bench, report_id, **options):
    page = comparisons.pairs(bench.runtime, report_id, **options)
    return [pair.status for pair in page.pairs]


def test_invoices_are_checked_against_a_ledger(bench, tmp_path):
    invoices = bench.process("invoices.pdf", invoice_pdf(1, 2, 3, 4))
    booked = bench.process("ledger.xlsx", ledger(tmp_path, 1, 2, 3, 5))
    report_id = compare(bench, [invoices], [booked])
    report = comparisons.get(bench.runtime, report_id)
    assert (report.name, report.summary["matched"]) == ("March", 3)
    assert all(total.count(".") == 1 for total in report.summary["left_total"].values())
    assert (report.summary["left_only"], report.summary["right_only"]) == (1, 1)
    assert [document["filename"] for document in report.left_documents] == ["invoices.pdf"]
    assert statuses(bench, report_id) == [*["matched"] * 3, "left_only", "right_only"]
    assert statuses(bench, report_id, status=PairStatus.LEFT_ONLY) == ["left_only"]


def test_two_pdfs_are_compared_line_by_line(bench):
    ours = make_spec(7, "classic")
    first = ours.items[0]
    theirs = replace(ours, items=(replace(first, description="Something else"), *ours.items[1:]))
    left = bench.process("ours.pdf", specs_pdf([ours]))
    right = bench.process("theirs.pdf", specs_pdf([theirs]))
    [pair] = comparisons.pairs(bench.runtime, compare(bench, [left], [right])).pairs
    assert pair.status == "mismatched"
    assert {difference["field"] for difference in pair.differences} == {
        "line_items.0",
        "line_items.right.0",
    }


def test_a_wrong_amount_in_the_ledger_is_shown_with_the_gap(bench, tmp_path):
    invoices = bench.process("invoices.pdf", invoice_pdf(1))
    spec = make_spec(1, "classic")
    rows = [["Invoice No", "Date", "Supplier", "Total"]]
    rows += [[spec.number, spec.issued.isoformat(), spec.supplier.name, float(spec.total) + 9]]
    booked = bench.process("ledger.xlsx", workbook({"Ledger": rows}))
    [pair] = comparisons.pairs(bench.runtime, compare(bench, [invoices], [booked])).pairs
    assert pair.status == "mismatched"
    [difference] = pair.differences
    assert (difference["field"], Decimal(difference["delta"])) == ("total", 9)
    assert "tax" in pair.not_compared


INVOICE = [
    "Acme Trading Ltd",
    "12 High Street, London",
    "INVOICE",
    "Invoice number: A-1",
    "Invoice date: 2026-03-14",
    "Subtotal 87.49 USD",
    "VAT 20% 17.50 USD",
    "Total 104.99 USD",
]
PAPER = Paper(
    number="A-1",
    title="INVOICE",
    supplier="Acme Trading Ltd",
    day="2026-03-14",
    currency="USD",
    subtotal="87.49",
    taxes=(("17.50", "20%"),),
    total="104.99",
)


def printed(lines=INVOICE, **other) -> bytes:
    return text_pdf(lines, papers=[replace(PAPER, **other)])


def booked(*cells: str, heading="Net,VAT,Total") -> bytes:
    """A list with one entry."""
    row = ["A-1", "2026-03-14", "Acme Trading Ltd", *cells]
    return f"Invoice No,Date,Supplier,{heading}\n{','.join(row)}\n".encode()


def only_pair(bench, left: bytes, right: bytes):
    ours, theirs = bench.process("printed.pdf", left), bench.process("list.csv", right)
    report_id = compare(bench, [ours], [theirs])
    [pair] = comparisons.pairs(bench.runtime, report_id).pairs
    return pair, comparisons.get(bench.runtime, report_id).summary


def test_amounts_that_a_formula_left_unrounded_are_equal(bench):
    pair, summary = only_pair(bench, printed(), booked("87.49", "17.498", "104.988"))
    assert (pair.status, pair.differences) == ("matched", [])
    assert pair.right["total"] == "104.988"
    assert summary["left_total"] == summary["right_total"] == {"USD": "104.99"}


def test_a_total_that_can_not_be_read_is_not_equal_to_anything(bench):
    pair, _ = only_pair(bench, printed(), booked("87.49", "17.50", "#REF!"))
    assert pair.status == "mismatched"
    [difference] = pair.differences
    assert (difference["field"], difference["left"]) == ("total", "104.99")
    assert (difference["right"], difference["delta"]) == (None, None)


def test_a_total_that_can_not_be_read_on_paper_is_a_difference_as_well(bench):
    without = printed(INVOICE[:-1], total=None)
    pair, _ = only_pair(bench, without, booked("87.49", "17.50", "104.99"))
    assert [(one["field"], one["left"], one["right"]) for one in pair.differences] == [
        ("total", None, "104.99")
    ]


def test_a_list_of_net_amounts_is_compared_by_these(bench):
    pair, summary = only_pair(bench, printed(), booked("87.49", "17.50", heading="Net,VAT"))
    assert (pair.status, pair.not_compared) == (
        "matched",
        ["customer_name", "currency", "total", "line_items"],
    )
    assert (summary["left_total"], summary["right_total"]) == ({}, {})


class TestCreditNotes:
    head = ("CREDIT NOTE", "Credit note no: A-1", "Invoice date: 2026-03-14")

    def printed(self, *lines: str, **answers) -> bytes:
        return printed(
            [*INVOICE[:2], *self.head, *lines], title="CREDIT NOTE", kind="credit_note", **answers
        )

    @pytest.fixture
    def note(self) -> bytes:
        return self.printed(*INVOICE[5:])

    def test_one_that_is_booked_with_a_minus_is_equal(self, bench, note):
        pair, summary = only_pair(bench, note, booked("-87.49", "-17.50", "-104.99"))
        assert (pair.status, pair.differences) == ("matched", [])
        assert (pair.left["subtotal"], pair.left["tax"]) == ("-87.49", "-17.50")
        assert (pair.left["total"], pair.right["total"]) == ("-104.99", "-104.99")
        assert summary["left_total"] == summary["right_total"] == {"USD": "-104.99"}

    def test_a_discount_makes_one_with_a_minus_smaller_as_well(self, bench):
        note = self.printed(
            "Subtotal -92.49 USD",
            "Discount 5.00 USD",
            "VAT 20% -17.50 USD",
            "Total -104.99 USD",
            subtotal="-92.49",
            discount="5.00",
            taxes=(("-17.50", "20%"),),
            total="-104.99",
        )
        pair, _ = only_pair(bench, note, booked("-87.49", "-17.50", "-104.99"))
        assert (pair.left["subtotal"], pair.status) == ("-92.49", "matched")

    def test_one_that_is_booked_like_an_invoice_is_a_difference(self, bench, note):
        pair, _ = only_pair(bench, note, booked("87.49", "17.50", "104.99"))
        total = next(one for one in pair.differences if one["field"] == "total")
        assert (total["left"], total["right"]) == ("-104.99", "104.99")
        assert Decimal(total["delta"]) == Decimal("209.98")


def test_each_side_can_have_several_documents(bench, tmp_path):
    left = [bench.process(f"{seed}.pdf", invoice_pdf(seed)) for seed in (1, 2)]
    right = bench.process("ledger.csv", ledger(tmp_path, 1, 2, name="ledger.csv"))
    report = comparisons.get(bench.runtime, compare(bench, left, [right]))
    assert report.summary["matched"] == 2


def test_a_comparison_without_a_name_is_called_after_its_files(bench, tmp_path):
    left = [bench.process(f"{seed}.pdf", invoice_pdf(seed)) for seed in (1, 2, 3)]
    right = bench.process("ledger.xlsx", ledger(tmp_path, 1, 2))
    report_id = comparisons.compare(bench.runtime, "  ", left, [right])
    assert comparisons.get(bench.runtime, report_id).name == "1.pdf and 2 more against ledger.xlsx"
    turned = comparisons.compare(bench.runtime, "", [right], left[:2])
    assert comparisons.get(bench.runtime, turned).name == "ledger.xlsx against 1.pdf and 1 more"


def test_very_long_file_names_leave_room_for_both(bench):
    left = bench.process("a" * 150 + ".pdf", invoice_pdf(1))
    right = bench.process("b" * 150 + ".pdf", invoice_pdf(2))
    name = comparisons.get(
        bench.runtime, comparisons.compare(bench.runtime, "", [left], [right])
    ).name
    assert len(name) <= 200
    assert (name.count("a") > 70, name.count("b") > 70) == (True, True)


def test_one_pair_is_shown_with_its_neighbours(bench, tmp_path):
    invoices = bench.process("invoices.pdf", invoice_pdf(1, 2, 3))
    booked = bench.process("ledger.xlsx", ledger(tmp_path, 1, 3, 4))
    report_id = compare(bench, [invoices], [booked])
    assert statuses(bench, report_id) == ["matched", "left_only", "matched", "right_only"]

    second = comparisons.pair(bench.runtime, report_id, 2)
    assert (second.pair.position, second.number, second.previous, second.next) == (2, 2, 1, 3)
    last = comparisons.pair(bench.runtime, report_id, 4)
    assert (last.previous, last.next) == (3, None)

    equal = comparisons.pair(bench.runtime, report_id, 3, PairStatus.MATCHED)
    assert (equal.number, equal.previous, equal.next) == (2, 1, None)
    with pytest.raises(NotFound):
        comparisons.pair(bench.runtime, report_id, 5)


def test_a_report_knows_when_its_invoices_have_changed(bench, tmp_path):
    invoices = bench.process("invoices.pdf", invoice_pdf(1))
    booked = bench.process("ledger.xlsx", ledger(tmp_path, 1))
    others = bench.process("other.pdf", invoice_pdf(2))
    report_id = compare(bench, [invoices], [booked])

    def outdated():
        return comparisons.is_outdated(bench.runtime, report_id)

    [record], [other] = bench.records(invoices), bench.records(others)
    reviews.correct(bench.runtime, other.id, other.version, {"total": "1.00"})
    reviews.decide(bench.runtime, record.id, record.version, "approved")
    assert not outdated()

    [record] = bench.records(invoices)
    reviews.correct(bench.runtime, record.id, record.version, {"total": "1.00"})
    assert outdated()
    report_id = compare(bench, [invoices], [booked])
    assert not outdated()

    documents.reprocess(bench.runtime, booked, "all")
    bench.run()
    assert outdated()
    report_id = compare(bench, [invoices], [booked])
    documents.delete(bench.runtime, booked)
    assert outdated()


def test_a_file_that_adds_nothing_is_still_listed(bench, tmp_path):
    letter = bench.process("letter.pdf", text_pdf(["Dear partner,", "thank you."]))
    invoices = bench.process("invoices.pdf", invoice_pdf(1))
    booked = bench.process("ledger.xlsx", ledger(tmp_path, 1))
    report = comparisons.get(bench.runtime, compare(bench, [invoices, letter], [booked]))
    listed = [(document["filename"], document["invoices"]) for document in report.left_documents]
    assert listed == [("invoices.pdf", 1), ("letter.pdf", 0)]


def test_invoices_that_were_set_aside_do_not_count(bench, tmp_path):
    invoices = bench.process("invoices.pdf", invoice_pdf(1, 2))
    booked = bench.process("ledger.xlsx", ledger(tmp_path, 1))
    second = bench.records(invoices)[1]
    reviews.decide(bench.runtime, second.id, second.version, "rejected")
    report = comparisons.get(bench.runtime, compare(bench, [invoices], [booked]))
    assert (report.summary["matched"], report.summary["left_only"]) == (1, 0)


def test_a_report_stays_as_it_was(bench, tmp_path):
    invoices = bench.process("invoices.pdf", invoice_pdf(1))
    booked = bench.process("ledger.xlsx", ledger(tmp_path, 1))
    report_id = compare(bench, [invoices], [booked])
    [record] = bench.records(invoices)
    reviews.correct(bench.runtime, record.id, record.version, {"total": "1.00"})
    documents.delete(bench.runtime, booked)
    [pair] = comparisons.pairs(bench.runtime, report_id).pairs
    assert Decimal(pair.left["total"]) == make_spec(1, "classic").total
    assert pair.right["filename"] == "ledger.xlsx"


def test_reports_are_listed_newest_first_and_can_be_deleted(bench, tmp_path):
    invoices = bench.process("invoices.pdf", invoice_pdf(1))
    booked = bench.process("ledger.xlsx", ledger(tmp_path, 1))
    ids = [
        comparisons.compare(bench.runtime, name, [invoices], [booked]) for name in ("One", "Two")
    ]
    listed = comparisons.latest(bench.runtime)
    assert ([report.name for report in listed.items], listed.more) == (["Two", "One"], False)
    listed = comparisons.latest(bench.runtime, limit=1)
    assert ([report.name for report in listed.items], listed.more) == (["Two"], True)
    comparisons.delete(bench.runtime, ids[0])
    assert [report.name for report in comparisons.latest(bench.runtime).items] == ["Two"]
    with pytest.raises(NotFound):
        comparisons.get(bench.runtime, ids[0])


class TestRefusals:
    def test_a_document_that_does_not_exist(self, bench):
        known = bench.process("a.pdf", invoice_pdf(1))
        with pytest.raises(NotFound):
            compare(bench, [known], [uuid4()])

    def test_a_document_that_is_still_being_read(self, bench):
        known = bench.process("a.pdf", invoice_pdf(1))
        waiting = bench.upload("b.pdf", invoice_pdf(2))
        with pytest.raises(Conflict, match=r"b\.pdf is still being processed"):
            compare(bench, [known], [waiting])

    def test_a_side_without_invoices(self, bench):
        known = bench.process("a.pdf", invoice_pdf(1))
        letter = bench.process("letter.pdf", text_pdf(["Dear partner,", "thank you."]))
        with pytest.raises(Invalid) as refusal:
            compare(bench, [known], [letter])
        assert refusal.value.field == "right"
        with pytest.raises(Invalid):
            compare(bench, [], [known])

    def test_the_same_document_on_both_sides(self, bench):
        known = bench.process("a.pdf", invoice_pdf(1))
        with pytest.raises(Invalid):
            compare(bench, [known], [known])

    def test_more_than_can_be_compared_at_once(self, bench, tmp_path, monkeypatch):
        monkeypatch.setattr(comparisons, "MOST_ENTRIES", 2)
        invoices = bench.process("invoices.pdf", invoice_pdf(1))
        booked = bench.process("ledger.xlsx", ledger(tmp_path, 1, 2, 3))
        with pytest.raises(Invalid, match="at most 2"):
            compare(bench, [invoices], [booked])


def test_a_report_can_be_exported(bench):
    ours = b"Invoice No,Date,Supplier,Total\nA-1,2026-03-01,=1+1 Ltd,10\nA-2,2026-03-02,B Ltd,5\n"
    theirs = b"Invoice No,Date,Supplier,Total\nA-1,2026-03-01,=1+1 Ltd,12.5\n"
    left, right = bench.process("a.csv", ours), bench.process("b.csv", theirs)
    lines = comparisons.export(bench.runtime, compare(bench, [left], [right]))
    table = list(csv.DictReader(io.StringIO(b"".join(lines).decode("utf-8-sig"), newline="")))
    assert [row["Result"] for row in table] == ["Different", "Only left"]
    assert table[0]["Left total"] == "10.00"
    assert table[0]["Right total"] == "12.50"
    assert table[0]["Differences"] == "total: 10.00 / 12.50 (+2.50)"
    assert table[0]["Left supplier"] == "'=1+1 Ltd"
    assert table[1]["Right number"] == ""
    assert (table[0]["Left page"], table[0]["Left sheet"], table[0]["Left row"]) == ("", "", "2")


def test_dates_and_files_are_part_of_a_report(bench):
    rows = [["Invoice No", "Date", "Supplier", "Total"], ["A-1", "2026-03-01", "Acme Ltd", 10]]
    left = bench.process("a.xlsx", workbook({"A": rows}))
    right = bench.process("b.csv", b"Invoice No,Date,Supplier,Total\nA-1,2026-03-01,Acme Ltd,10\n")
    [pair] = comparisons.pairs(bench.runtime, compare(bench, [left], [right])).pairs
    assert date.fromisoformat(pair.left["invoice_date"]) == date(2026, 3, 1)
    assert pair.left["total"] == "10.00"
    assert (pair.left["filename"], pair.left["sheet"], pair.left["row"]) == ("a.xlsx", "A", 2)
    assert (pair.right["filename"], pair.right["sheet"], pair.right["row"]) == ("b.csv", None, 2)
    [record] = bench.records(left)
    assert pair.left["record_id"] == str(record.id)
    with bench.runtime.database.session() as session:
        assert session.query(Reconciliation).count() == 1
