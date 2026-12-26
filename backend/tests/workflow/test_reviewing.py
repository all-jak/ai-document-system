from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from evaluation.synthetic import make_spec
from sqlalchemy import select

from docintel.db.models import Chunk, Correction
from docintel.db.types import ChunkKind, DocumentStatus, ReviewStatus
from docintel.domain.invoice import LINE_COLUMNS
from docintel.services import invoices, reviews
from docintel.services.errors import Conflict, Invalid, NotFound
from tests.support.files import invoice_pdf, text_pdf, with_damaged_page, workbook
from tests.support.papers import Paper

pytestmark = pytest.mark.services


def codes(bench, document_id):
    return [issue.code for issue in bench.issues(document_id)]


def test_a_correction_is_checked_like_an_extracted_value(bench, ana):
    document_id = bench.process("wrong.pdf", invoice_pdf(3, fault="total"))
    [record] = bench.records(document_id)
    right = make_spec(3, "classic").total
    assert "total_mismatch" in codes(bench, document_id)

    reviews.correct(bench.runtime, record.id, record.version, {"total": str(right)}, user_id=ana)

    [corrected] = bench.records(document_id)
    assert corrected.total == right
    assert corrected.fields["total"]["status"] == "corrected"
    assert corrected.fields["total"]["evidence"] == record.fields["total"]["evidence"]
    assert corrected.review_status is ReviewStatus.PASSED
    assert codes(bench, document_id) == []
    assert bench.document(document_id).status is DocumentStatus.COMPLETED


def test_a_wrong_correction_is_reported_too(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    reviews.correct(bench.runtime, record.id, record.version, {"tax": "1.00"}, user_id=ana)
    assert "total_mismatch" in codes(bench, document_id)
    assert bench.document(document_id).status is DocumentStatus.NEEDS_REVIEW


PAPER = Paper(
    number="A-1001",
    supplier="Acme Ltd",
    day="13 May 2026",
    iso="2026-05-13",
    currency="EUR",
    subtotal="100.00",
    taxes=(("20.00", "20%"),),
    total="120.00",
)


def test_a_corrected_tax_is_compared_with_the_rate_on_the_page(bench, ana):
    page = ["INVOICE", "Acme Ltd", "Invoice number: A-1001", "Invoice date: 13 May 2026"]
    amounts = ["Subtotal: 100.00 EUR", "VAT 20%: 25.00 EUR", "Total: 125.00 EUR"]
    paper = replace(PAPER, taxes=(("25.00", "20%"),), total="125.00")
    document_id = bench.process("rate.pdf", text_pdf([*page, *amounts], papers=[paper]))
    [record] = bench.records(document_id)
    assert "tax_mismatch" in codes(bench, document_id)
    right = {"tax": "20.00", "total": "120.00"}
    reviews.correct(bench.runtime, record.id, record.version, right, user_id=ana)
    assert "tax_mismatch" not in codes(bench, document_id)
    [record] = bench.records(document_id)
    reviews.correct(bench.runtime, record.id, record.version, {"tax": "30.00"}, user_id=ana)
    assert "tax_mismatch" in codes(bench, document_id)


def test_who_chooses_the_type_has_seen_what_the_document_calls_itself(bench, ana):
    page = ["CORRECTED INVOICE", "Acme Ltd", "Invoice number: A-1001", "Invoice date: 13 May 2026"]
    amounts = ["Bill to: Globex Ltd", "Subtotal: 100.00 EUR", "VAT 20%: 20.00 EUR"]
    paper = replace(PAPER, title="CORRECTED INVOICE", customer="Globex Ltd", kind="correction")
    content = text_pdf([*page, *amounts, "Total: 120.00 EUR"], papers=[paper])
    document_id = bench.process("corrected.pdf", content)
    [record] = bench.records(document_id)
    assert (record.document_type, record.fields["looks_like"]) == ("credit_note", "correction")
    reviews.correct(bench.runtime, record.id, 1, {"customer_name": "Globex Inc"}, user_id=ana)
    assert "not_an_invoice" in codes(bench, document_id)
    reviews.correct(bench.runtime, record.id, 2, {"document_type": "invoice"}, user_id=ana)
    assert "not_an_invoice" not in codes(bench, document_id)


def test_every_change_is_kept_with_who_and_what(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    changes = {"supplier_name": "Acme Ltd", "invoice_date": "2026-05-04"}
    reviews.correct(bench.runtime, record.id, record.version, changes, user_id=ana)
    with bench.runtime.database.session() as session:
        rows = session.scalars(select(Correction).order_by(Correction.field)).all()
    assert [(row.field, row.new_value, row.user_id) for row in rows] == [
        ("invoice_date", "2026-05-04", ana),
        ("supplier_name", "Acme Ltd", ana),
    ]
    assert rows[1].old_value == record.supplier_name
    [corrected] = bench.records(document_id)
    assert corrected.invoice_date == date(2026, 5, 4)


def test_the_history_tells_what_became_of_each_line(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    first, second = (line.description for line in lines_of(bench, document_id)[:2])
    lines = [{"was": 1, "quantity": "7"}, {"description": "Postage", "amount": "5.00"}]
    changes = {"line_items": lines}
    reviews.correct(bench.runtime, record.id, record.version, changes, user_id=ana)
    [step] = invoices.history(bench.runtime, record.id)
    [change] = step.changes
    assert [line["description"] for line in change.old[:2]] == [first, second]
    now = [(line["was"], line["description"], line["quantity"]) for line in change.new]
    assert now == [(1, second, "7"), (None, "Postage", None)]


@pytest.mark.parametrize(("typed", "kept"), [("1e3", "1000"), ("12.5E-1", "1.25")])
def test_numbers_are_kept_in_the_way_people_write_them(bench, ana, typed, kept):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    changes = {"total": typed}
    reviews.correct(bench.runtime, record.id, record.version, changes, user_id=ana)
    [step] = invoices.history(bench.runtime, record.id)
    assert [change.new for change in step.changes] == [kept]


def test_two_people_cannot_overwrite_each_other(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    reviews.correct(bench.runtime, record.id, record.version, {"tax": "1.00"}, user_id=ana)
    with pytest.raises(Conflict) as caught:
        reviews.correct(bench.runtime, record.id, record.version, {"tax": "2.00"}, user_id=ana)
    assert caught.value.code == "changed_meanwhile"
    assert bench.records(document_id)[0].tax == Decimal("1.00")


@pytest.mark.parametrize(
    ("field", "value", "where"),
    [
        ("total", "a lot", "total"),
        ("total", "NaN", "total"),
        ("total", "1000000000000", "total"),
        ("invoice_date", "31.02.2026", "invoice_date"),
        ("currency", "XYZ", "currency"),
        ("colour", "blue", "colour"),
        ("line_items", "none", "line_items"),
        ("line_items", [{"unit_price": "1000000000000"}], "line_items.0.unit_price"),
        ("line_items", [{"amount": 5}, {"tax_rate": "2096"}], "line_items.1.tax_rate"),
        ("line_items", [{"tax_rate": -5}], "line_items.0.tax_rate"),
    ],
)
def test_a_value_that_makes_no_sense_is_refused(bench, ana, field, value, where):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    with pytest.raises(Invalid) as caught:
        reviews.correct(bench.runtime, record.id, record.version, {field: value}, user_id=ana)
    assert caught.value.field == where
    assert bench.records(document_id)[0].version == record.version


def test_a_value_can_be_removed(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    reviews.correct(bench.runtime, record.id, record.version, {"customer_name": None}, user_id=ana)
    [corrected] = bench.records(document_id)
    assert corrected.customer_name is None
    assert "missing_field" in codes(bench, document_id)


def test_confirming_an_uncertain_value_settles_it(bench, ana):
    # 03/04/2026 can be March or April, so a person has to say which.
    page = ["INVOICE", "Acme Ltd", "Invoice number: A-1001", "Invoice date: 03/04/2026"]
    either = replace(PAPER, day="03/04/2026", iso=None, subtotal=None, taxes=(), total="100.00")
    content = text_pdf([*page, "Total: 100.00 EUR"], papers=[either])
    document_id = bench.process("unclear.pdf", content)
    [record] = bench.records(document_id)
    assert "uncertain_value" in codes(bench, document_id)
    same = {"invoice_date": record.invoice_date.isoformat()}
    reviews.correct(bench.runtime, record.id, record.version, same, user_id=ana)
    assert "uncertain_value" not in codes(bench, document_id)


def test_line_items_are_replaced_as_a_whole(bench, ana):
    document_id = bench.process("sum.pdf", invoice_pdf(3, fault="sum"))
    [record] = bench.records(document_id)
    assert "line_sum_mismatch" in codes(bench, document_id)
    items = [{"description": "Everything", "quantity": "1", "amount": str(record.subtotal)}]
    reviews.correct(bench.runtime, record.id, record.version, {"line_items": items}, user_id=ana)
    [corrected] = bench.records(document_id)
    with bench.runtime.database.session() as session:
        lines = session.merge(corrected).lines
        assert [(line.description, line.amount) for line in lines] == [
            ("Everything", record.subtotal)
        ]
    assert "line_sum_mismatch" not in codes(bench, document_id)


def lines_of(bench, document_id):
    [record] = bench.records(document_id)
    with bench.runtime.database.session() as session:
        return list(session.merge(record).lines)


def sent(line, was):
    """A line as the web app sends it back when nobody changed it."""
    values = {name: getattr(line, name) for name in LINE_COLUMNS}
    return {name: None if value is None else str(value) for name, value in values.items()} | {
        "was": was
    }


def test_a_line_that_was_there_keeps_its_place_on_the_page(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    before = lines_of(bench, document_id)
    items = [
        {**sent(before[1], was=1), "description": "Something else"},
        sent(before[0], was=0),
        {"description": "Postage", "amount": "3.00"},
    ]
    reviews.correct(bench.runtime, record.id, record.version, {"line_items": items}, user_id=ana)
    after = lines_of(bench, document_id)
    assert [line.evidence for line in after] == [before[1].evidence, before[0].evidence, None]
    assert [line.status for line in after] == [
        {"description": "corrected"},
        {},
        {"description": "corrected", "amount": "corrected"},
    ]


def test_the_discount_and_the_tax_of_a_line_can_be_corrected(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    first = lines_of(bench, document_id)[0]
    half = str(first.amount / 2)

    def correct(line):
        [record] = bench.records(document_id)
        others = [{"was": n} for n in range(1, len(lines_of(bench, document_id)))]
        reviews.correct(
            bench.runtime,
            record.id,
            record.version,
            {"line_items": [{"was": 0, **line}, *others], "subtotal": None, "total": None},
            user_id=ana,
        )
        return [code for code in codes(bench, document_id) if code.startswith("line_")]

    assert correct({"amount": half}) == ["line_amount_mismatch"]
    assert correct({"amount": half, "discount_rate": "50"}) == []
    assert correct({"amount": half, "discount_rate": None, "discount": half}) == []
    line = lines_of(bench, document_id)[0]
    assert (line.discount_rate, line.discount) == (None, first.amount / 2)
    assert line.status == {"amount": "corrected", "discount": "corrected"}
    with pytest.raises(Invalid) as caught:
        correct({"discount_rate": "120"})
    assert caught.value.field == "line_items.0.discount_rate"


def test_an_unclear_line_is_settled_by_sending_it(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    with bench.runtime.database.session() as session, session.begin():
        session.merge(record).lines[0].status = {"description": "uncertain"}
    reviews.correct(bench.runtime, record.id, record.version, {"currency": "EUR"}, user_id=ana)
    assert codes(bench, document_id) == ["uncertain_value"]

    items = [sent(line, was) for was, line in enumerate(lines_of(bench, document_id))]
    [record] = bench.records(document_id)
    reviews.correct(bench.runtime, record.id, record.version, {"line_items": items}, user_id=ana)
    assert codes(bench, document_id) == []
    assert lines_of(bench, document_id)[0].status == {"description": "corrected"}


def test_what_is_not_sent_of_a_line_stays_as_it_was(bench, ana):
    """Whoever corrects one value doesn't vouch for the others."""
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    before = lines_of(bench, document_id)
    unclear = [{"description": "uncertain", "quantity": "uncertain"}, {"amount": "uncertain"}]
    with bench.runtime.database.session() as session, session.begin():
        for line, status in zip(session.merge(record).lines, unclear, strict=False):
            line.status = status
    items = [{"was": 0, "description": "Desk", "tax_rate": None}, {"was": 1}]
    reviews.correct(bench.runtime, record.id, record.version, {"line_items": items}, user_id=ana)
    first, second = lines_of(bench, document_id)
    assert (first.description, first.quantity, first.tax_rate) == ("Desk", before[0].quantity, None)
    assert first.status == {"description": "corrected", "quantity": "uncertain"}
    assert [getattr(second, name) for name in LINE_COLUMNS] == [
        getattr(before[1], name) for name in LINE_COLUMNS
    ]
    assert second.status == {"amount": "uncertain"}
    [issue] = [each for each in bench.issues(document_id) if each.code == "uncertain_value"]
    assert issue.message == "2 lines were hard to read. Please compare them with the page."


def test_a_person_can_confirm_that_a_line_has_no_quantity(bench, ana):
    """What OCR may have overlooked is marked as unclear, although nothing is there."""
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    with bench.runtime.database.session() as session, session.begin():
        line = session.merge(record).lines[0]
        line.quantity, line.status = None, {"quantity": "uncertain"}
    others = [{"was": number} for number in range(1, len(lines_of(bench, document_id)))]
    items = [{"was": 0, "quantity": None}, *others]
    reviews.correct(bench.runtime, record.id, record.version, {"line_items": items}, user_id=ana)
    first = lines_of(bench, document_id)[0]
    assert (first.quantity, first.status) == (None, {})
    assert codes(bench, document_id) == []


def test_a_line_that_never_was_is_refused(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    changes = {"line_items": [{"description": "Desk", "was": 99}]}
    with pytest.raises(Invalid) as caught:
        reviews.correct(bench.runtime, record.id, record.version, changes, user_id=ana)
    assert caught.value.field == "line_items.0.was"


def test_a_corrected_number_reveals_a_duplicate_and_clears_one(bench, ana):
    first = bench.process("march.pdf", invoice_pdf(3))
    second = bench.process("copy.pdf", invoice_pdf(3) + b"\n%")
    assert codes(bench, second) == ["duplicate_invoice"]
    [record] = bench.records(first)
    changes = {"invoice_number": "OTHER-1", "total": None, "tax": None, "subtotal": None}
    reviews.correct(bench.runtime, record.id, record.version, changes, user_id=ana)
    assert codes(bench, second) == []
    assert bench.document(second).status is DocumentStatus.COMPLETED

    [copy] = bench.records(second)
    back = {"invoice_number": "OTHER-1"}
    reviews.correct(bench.runtime, copy.id, copy.version, back, user_id=ana)
    assert codes(bench, second) == ["duplicate_invoice"]


def test_approving_takes_responsibility_for_open_problems(bench, ana):
    document_id = bench.process("wrong.pdf", invoice_pdf(3, fault="total"))
    [record] = bench.records(document_id)
    reviews.decide(bench.runtime, record.id, record.version, "approved", user_id=ana)
    [approved] = bench.records(document_id)
    assert approved.review_status is ReviewStatus.APPROVED
    assert approved.reviewed_by == ana
    assert approved.reviewed_at is not None
    assert "total_mismatch" in codes(bench, document_id)  # still on record
    assert bench.document(document_id).status is DocumentStatus.COMPLETED


def test_an_approved_record_is_open_again_after_a_change(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    reviews.decide(bench.runtime, record.id, record.version, "approved", user_id=ana)
    [record] = bench.records(document_id)
    reviews.correct(bench.runtime, record.id, record.version, {"tax": "1.00"}, user_id=ana)
    [record] = bench.records(document_id)
    assert record.review_status is ReviewStatus.NEEDS_REVIEW
    assert record.reviewed_by is None


def test_a_decision_can_be_taken_back(bench, ana):
    document_id = bench.process("wrong.pdf", invoice_pdf(3, fault="total"))
    [record] = bench.records(document_id)
    reviews.decide(bench.runtime, record.id, record.version, "rejected", user_id=ana)
    [record] = bench.records(document_id)
    reviews.decide(bench.runtime, record.id, record.version, "open", user_id=ana)
    assert bench.records(document_id)[0].review_status is ReviewStatus.NEEDS_REVIEW
    assert bench.document(document_id).status is DocumentStatus.NEEDS_REVIEW


def test_rejecting_the_first_copy_clears_the_second(bench, ana):
    first = bench.process("march.pdf", invoice_pdf(3))
    second = bench.process("copy.pdf", invoice_pdf(3) + b"\n%")
    [record] = bench.records(first)
    reviews.decide(bench.runtime, record.id, record.version, "rejected", user_id=ana)
    assert codes(bench, second) == []
    assert bench.document(second).status is DocumentStatus.COMPLETED


def test_a_problem_with_the_whole_document_can_be_accepted(bench, ana):
    document_id = bench.process("scan.pdf", with_damaged_page(invoice_pdf(3, 4), 2))
    [issue] = bench.issues(document_id)
    reviews.dismiss(bench.runtime, document_id, issue.id, user_id=ana)
    assert bench.document(document_id).status is DocumentStatus.COMPLETED
    [issue] = bench.issues(document_id)
    assert issue.dismissed_by == ana


def test_an_invoice_nobody_could_read_can_be_typed_in(bench, ana):
    document_id = bench.process("letter.pdf", text_pdf(["Dear customer,", "see you soon."]))
    record_id = reviews.add_by_hand(bench.runtime, document_id, first_page=1, user_id=ana)
    [record] = bench.records(document_id)
    assert record.id == record_id
    assert record.model is None
    changes = {
        "invoice_number": "B-1",
        "invoice_date": "2026-05-04",
        "supplier_name": "Acme Ltd",
        "customer_name": "Globex",
        "currency": "EUR",
        "subtotal": "100.00",
        "tax": "20.00",
        "total": "120.00",
        "line_items": [{"description": "Desk", "amount": "100.00"}],
    }
    reviews.correct(bench.runtime, record.id, record.version, changes, user_id=ana)
    assert codes(bench, document_id) == []
    assert bench.document(document_id).status is DocumentStatus.COMPLETED


def test_in_a_workbook_the_history_names_the_row_or_the_sheet(bench, ana):
    sheets = {
        "Ledger": [["Invoice No", "Date", "Supplier", "Total"], [None, "2026-03-01", "Acme", 5]],
        "Notes": [["Call the supplier"]],
    }
    document_id = bench.process("book.xlsx", workbook(sheets))
    [record] = bench.records(document_id)
    reviews.decide(bench.runtime, record.id, record.version, "approved", user_id=ana)
    typed_in = reviews.add_by_hand(bench.runtime, document_id, first_page=2, user_id=ana)
    reviews.decide(bench.runtime, typed_in, 1, "rejected", user_id=ana)
    messages = [event.message for event in bench.events(document_id)]
    assert "Approved the invoice on sheet Ledger, row 2" in messages
    assert "Set aside the invoice on sheet Notes" in messages


def test_more_invoices_can_be_typed_in_for_a_page_that_has_one(bench, ana):
    """Such as receipts that were scanned side by side, of which only one was read."""
    document_id = bench.process("march.pdf", invoice_pdf(3, 4))
    first, last = bench.records(document_id)
    more = [
        reviews.add_by_hand(bench.runtime, document_id, first_page=1, user_id=ana) for _ in "ab"
    ]
    records = bench.records(document_id)
    assert [record.id for record in records] == [first.id, last.id, *more]
    assert [record.first_page for record in records] == [1, 2, 1, 1]
    assert [record.version for record in records[:2]] == [first.version, last.version]


def test_an_invoice_can_only_be_typed_in_for_a_page_that_exists(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    with pytest.raises(Invalid):
        reviews.add_by_hand(bench.runtime, document_id, first_page=7, user_id=ana)


def known_to_search(bench, record_id, kind):
    with bench.runtime.database.session() as session:
        found = select(Chunk).where(Chunk.record_id == record_id, Chunk.kind == kind)
        return list(session.scalars(found.order_by(Chunk.text)))


def test_search_knows_about_a_correction(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    changes = {"supplier_name": "Zebra Works"}
    reviews.correct(bench.runtime, record.id, record.version, changes, user_id=ana)
    [whole] = known_to_search(bench, record.id, ChunkKind.RECORD)
    assert "Zebra Works" in whole.text


def test_goods_that_stay_the_same_are_not_looked_at_again(bench, ana, monkeypatch):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [record] = bench.records(document_id)
    before = known_to_search(bench, record.id, ChunkKind.TOPIC)
    monkeypatch.setattr(bench.runtime.embedder, "embed", lambda texts: [1 / 0 for _ in texts])
    reviews.correct(bench.runtime, record.id, record.version, {"tax": "1.00"}, user_id=ana)
    after = known_to_search(bench, record.id, ChunkKind.TOPIC)
    assert [chunk.text for chunk in after] == [chunk.text for chunk in before]
    assert [chunk.meaning_id for chunk in after] == [chunk.meaning_id for chunk in before]


def test_a_record_that_is_gone_says_so(bench, ana):
    document_id = bench.process("march.pdf", invoice_pdf(3))
    with pytest.raises(NotFound):
        reviews.correct(bench.runtime, document_id, 1, {"tax": "1"}, user_id=ana)
