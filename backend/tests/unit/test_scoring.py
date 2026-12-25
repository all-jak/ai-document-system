from collections import Counter
from datetime import date
from decimal import Decimal

from evaluation.labels import public_invoice, public_layout, public_receipt
from evaluation.scoring import (
    Found,
    Outcome,
    Reading,
    Scoreboard,
    align,
    compare,
    mistakes_in,
    problems_in,
)

from docintel.domain.invoice import Extracted, FieldStatus, Invoice, LineItem


def found(value):
    return Extracted(value=value, status=FieldStatus.FOUND, confidence=1)


def invoice(**values):
    result = Invoice()
    for name, value in values.items():
        setattr(result, name, type(getattr(result, name))(**found(value).model_dump()))
    return result


def test_each_field_is_right_wrong_missed_or_invented():
    label = {
        "invoice_number": "INV-1",
        "invoice_date": "2026-05-03",
        "supplier_name": "Acme Ltd",
        "customer_name": None,
        "tax": None,
        "total": "9.50",
    }
    got = invoice(
        invoice_number="INV-1",
        invoice_date=date(2026, 5, 4),
        supplier_name="ACME LIMITED",
        customer_name="Someone",
    )
    assert compare(label, got) == {
        "invoice_number": Outcome.CORRECT,
        "invoice_date": Outcome.WRONG,
        "supplier_name": Outcome.CORRECT,
        "customer_name": Outcome.INVENTED,
        "tax": Outcome.CORRECT_BLANK,
        "total": Outcome.MISSED,
    }


def test_fields_without_a_label_are_not_scored():
    assert compare({"total": "5"}, invoice(total=Decimal("5.00"))) == {"total": Outcome.CORRECT}


def test_a_public_label_with_name_and_address_accepts_only_the_name():
    label = {"supplier_name": "Kaufman, Cooper and Young 33451 Johnson Lake New Ann, NE 54138"}
    label = public_invoice({"seller": label["supplier_name"]})
    good, short, long = (
        "Kaufman, Cooper and Young",
        "Kaufman, Cooper",
        "Kaufman, Cooper and Young 33451",
    )
    assert compare(label, invoice(supplier_name=good))["supplier_name"] is Outcome.CORRECT
    assert compare(label, invoice(supplier_name=short))["supplier_name"] is Outcome.WRONG
    assert compare(label, invoice(supplier_name=long))["supplier_name"] is Outcome.WRONG


def test_public_invoice_labels_become_ours():
    label = public_invoice(
        {
            "header": {
                "invoice_no": "65321852",
                "invoice_date": "04/11/2021",
                "client": "Wells 148 Carroll",
            },
            "items": {
                "item_desc": "Lamp",
                "item_qty": "2,00",
                "item_net_price": "22,49",
                "item_net_worth": "44,98",
            },
            "summary": {
                "total_net_worth": "$ 1 194,76",
                "total_vat": "$ 19,48",
                "total_gross_worth": "$ 214,24",
            },
        }
    )
    assert label["invoice_date"] == "2021-04-11"
    assert label["subtotal"] == "1194.76"
    assert label["line_items"] == [
        {"description": "Lamp", "quantity": "2.00", "unit_price": "22.49", "amount": "44.98"}
    ]


def test_public_receipt_labels_become_ours():
    label = public_receipt(
        {
            "menu": [{"nm": "TART", "cnt": "1", "price": "13,000"}],
            "sub_total": {"subtotal_price": "18.181", "tax_price": "1,818"},
            "total": {"total_price": "20,000"},
        }
    )
    assert (label["subtotal"], label["tax"], label["total"]) == ("18181", "1818", "20000")
    assert "supplier_name" not in label
    assert label["line_items"][0]["amount"] == "13000"


def test_an_option_that_costs_something_is_a_line_of_a_public_receipt():
    """The set lists it below its item, but the sums contain it."""
    label = public_receipt(
        {
            "menu": [
                {"nm": "Milk tea", "price": "24,000", "sub": {"nm": "Pearls", "price": "4,000"}},
                {"nm": "Chicken", "price": "41,000", "sub": [{"nm": "Hot", "price": "0"}]},
            ],
            "sub_total": {"subtotal_price": "69,000"},
        }
    )
    assert [(item["description"], item["amount"]) for item in label["line_items"]] == [
        ("Milk tea", "24000"),
        ("Pearls", "4000"),
        ("Chicken", "41000"),
    ]


def test_an_option_that_the_sums_of_a_public_receipt_do_not_contain_is_no_line():
    label = public_receipt(
        {
            "menu": {"nm": "Lemonade", "price": "26,000", "sub": {"nm": "Big", "price": "26,000"}},
            "total": {"total_price": "26,000"},
        }
    )
    assert [item["description"] for item in label["line_items"]] == ["Lemonade"]


def test_a_single_item_of_a_public_receipt_may_only_have_a_price():
    label = public_receipt({"menu": {"nm": "Cheese", "cnt": "1", "unitprice": "13,636"}})
    assert label["line_items"] == [{"description": "Cheese", "amount": "13636"}]


def _texts(**texts):
    """How the public set of layouts writes down what is where on a page."""
    return {
        "TABLE": [[{"bbox": [[21.0, 456.8], [561.0, 384.8]]}]],
        "INVOICE_INFO": [],
        **{
            name: {"bbox": [[20.0, 649.4], [226.7, 733.4]], "text": text}
            for name, text in texts.items()
        },
    }


def test_public_layout_labels_become_ours():
    label = public_layout(
        _texts(
            NUMBER="INVOICE # INV/70-15/233",
            DATE="Invoice Date: 07-Sep-2002",
            DUE_DATE="Due Date : 09-Oct-2003",
            SELLER_NAME="Bailey Group",
            BUYER="Bill to:Spencer Schultz\n03449 Andrade Hill Suite 722\nTel:+(201)191-4589",
            SUB_TOTAL="SUB_TOTAL : 1240.85  $",
            TAX="TAX:VAT (5.99%):  14.42 $",
            TOTAL="BALANCE DUE : 1248.94 $",
        )
    )
    assert label == {
        "document_type": "invoice",
        "invoice_number": "INV/70-15/233",
        "invoice_date": "2002-09-07",
        "supplier_name": "Bailey Group",
        "customer_name": "Spencer Schultz",
        "subtotal": "1240.85",
        "tax": "14.42",
        "total": "1248.94",
    }


def test_what_a_public_layout_does_not_print_has_to_stay_blank():
    label = public_layout(_texts(BILL_TO="BILL_TO:\nSarah Ross\n073 Ayers Street Apt. 371"))
    assert label == {
        "document_type": "invoice",
        "invoice_number": None,
        "invoice_date": None,
        "customer_name": "Sarah Ross",
        "subtotal": None,
        "tax": None,
        "total": None,
    }


def test_what_a_public_layout_leaves_open_is_not_scored():
    """A logo may show the supplier's name, goods can be sent to somebody else than the
    customer, and nothing says what two different taxes come to."""
    label = public_layout(
        _texts(
            **{
                "SEND_TO": "SHIP_TO:\nAshley Moody",
                "TAX": "TAX:VAT (3%): 14.42",
                "GST(18%)": "GST(18%) : 43.35",
            }
        )
    )
    assert not label.keys() & {"supplier_name", "customer_name", "tax", "currency", "line_items"}
    label = public_layout(
        _texts(**{"GST(9%)": "GST(9%) : 12.80", "AMOUNT_DUE": "AMOUNT_DUE : 148.28 EUR"})
    )
    assert (label["tax"], label["total"]) == ("12.80", "148.28")


def test_line_items_are_matched_whatever_their_order():
    label = {
        "line_items": [
            {"description": "Blue widget", "quantity": "2", "amount": "20.00"},
            {"description": "Red widget", "quantity": "1", "amount": "5.00"},
        ]
    }
    got = invoice()
    got.line_items = [
        LineItem(description="Red widget", quantity=Decimal(1), amount=Decimal(5)),
        LineItem(description="Blue widget", quantity=Decimal(3), amount=Decimal(20)),
        LineItem(description="Ghost", quantity=Decimal(1), amount=Decimal(1)),
    ]
    board = Scoreboard()
    board.add(label, got)
    assert (board.items_right, board.items_expected, board.items_returned) == (1, 2, 3)
    assert round(board.item_f1, 2) == 0.4


def test_the_scoreboard_adds_up():
    board = Scoreboard()
    board.add({"total": "5", "tax": None}, invoice(total=Decimal(5)))
    board.add({"total": "5", "tax": None}, invoice(total=Decimal(6), tax=Decimal(1)))
    assert board.accuracy("total") == 0.5
    assert board.accuracy() == 0.5
    assert board.invented == 1
    assert board.exact_documents == 1


def told(*issues, flagged=False, **values):
    return Found(invoice(**values), flagged, frozenset(issues))


def test_the_invoices_of_a_file_are_paired_by_number_and_then_by_place():
    labels = [
        {"invoice_number": "INV-1"},
        {"invoice_number": None, "total": "7"},
        {"invoice_number": "INV-3"},
    ]
    one, other, third = (
        told(invoice_number="INV 3"),
        told(total=Decimal(7)),
        told(invoice_number="INV-1"),
    )
    assert align(labels, [one, other, third]) == [
        (labels[0], third),
        (labels[1], other),
        (labels[2], one),
    ]


def test_an_invoice_without_a_number_is_looked_for_between_its_neighbours():
    labels = [
        {"invoice_number": "INV-1", "total": "1"},
        {"invoice_number": None, "total": "2"},
        {"invoice_number": "INV-3", "total": "3"},
        {"invoice_number": None, "total": "4"},
    ]
    one, three, other = (
        told(invoice_number="INV-1"),
        told(invoice_number="INV-3"),
        told(total=Decimal(9)),
    )
    assert align(labels, [one, three, other]) == [
        (labels[0], one),
        (labels[1], None),
        (labels[2], three),
        (labels[3], other),
    ]


def test_among_invoices_without_a_number_the_one_that_agrees_belongs_to_the_label():
    labels = [{"invoice_number": None, "total": "1"}, {"invoice_number": None, "total": "2"}]
    two = told(total=Decimal(2))
    assert align(labels, [two]) == [(labels[0], None), (labels[1], two)]


def test_an_invoice_that_was_not_found_or_does_not_exist_stays_alone():
    label = {"invoice_number": "INV-1"}
    more = told(invoice_number="INV-9")
    assert align([label], []) == [(label, None)]
    assert align([label], [told(invoice_number="INV-1"), more])[1] == (None, more)


def test_what_needs_a_look_is_held_against_what_got_one():
    clean, faulty = {"total": "5"}, {"total": "5", "expected_issues": ["total_mismatch"]}
    board = Scoreboard()
    board.add_found(clean, told(total=Decimal(5)))
    board.add_found(clean, told(total=Decimal(6)))
    board.add_found(clean, told("low_confidence", total=Decimal(5), flagged=True))
    board.add_found(faulty, told("total_mismatch", total=Decimal(5), flagged=True))
    board.add_found(clean, told("total_mismatch", total=Decimal(6), flagged=True))
    looks = (board.straight_through, board.slipped_through, board.needless_looks, board.caught)
    assert looks == (1, 1, 1, 2)


def test_a_problem_on_the_page_should_be_named():
    label = {
        "document_type": "invoice",
        "invoice_number": None,
        "tax": None,
        "total": "5",
        "expected_issues": ["line_sum_mismatch"],
    }
    board = Scoreboard()
    board.add_found(label, told("missing_field:invoice_number", total=Decimal(5), flagged=True))
    assert board.problems == {
        "missing_field:invoice_number": Counter(expected=1, named=1, flagged=1),
        "line_sum_mismatch": Counter(expected=1, flagged=1),
    }


def test_a_receipt_needs_a_date_but_neither_a_number_nor_a_customer():
    label = {"document_type": "receipt", "invoice_number": None, "customer_name": None}
    assert problems_in(label) == set()
    assert problems_in(label | {"invoice_date": None}) == {"missing_field:invoice_date"}


def test_an_invoice_needs_no_subtotal():
    """The lines and the tax explain the total as well."""
    label = {"document_type": "invoice", "subtotal": None, "tax": "1.90", "total": "11.90"}
    assert problems_in(label) == set()


def test_words_count_as_read_only_letter_for_letter():
    printed = ["Total", "due:", "1,024.50", "1,024.50", "Acme"]
    read = ["Acme", "Total", "due", "1,024.50", "1,024.58", "more"]
    assert Reading.of(printed, read) == Reading(words=5, right=3, numbers=2, numbers_right=1)
    twice = Reading(1, 1, 1, 0) + Reading(2, 1, 0, 0)
    assert twice == Reading(3, 2, 1, 0)


def test_invoices_that_are_absent_or_made_up_are_counted():
    board = Scoreboard()
    board.add_found({"total": "5", "tax": None}, None)
    board.add_found(None, told(total=Decimal(5)))
    assert (board.absent, board.made_up) == (1, 1)
    assert (board.documents, board.exact_documents) == (1, 0)
    assert board.missed == 1


def test_scoreboards_of_several_groups_add_up():
    one, other = Scoreboard(), Scoreboard()
    faulty = {"total": "5", "expected_issues": ["total_mismatch"]}
    one.add_found(faulty, told("total_mismatch", total=Decimal(5), flagged=True))
    other.add_found(faulty, told(total=Decimal(5)))
    other.add_found(None, told())
    one.merge(other)
    assert one.problems["total_mismatch"] == Counter(expected=2, named=1, flagged=1)
    assert (one.caught, one.slipped_through, one.made_up) == (1, 1, 1)


def test_every_mistake_is_written_down_with_what_is_printed():
    label = {
        "invoice_number": "INV-1",
        "total": "9.50",
        "tax": None,
        "line_items": [
            {"description": "Blue widget", "quantity": "2", "amount": "20.00"},
            {"description": "Red widget", "quantity": "1", "amount": "5.00"},
        ],
    }
    got = invoice(invoice_number="INV-7", total=Decimal("9.50"), tax=Decimal("1.00"))
    got.line_items = [
        LineItem(description="Blue widget", quantity=Decimal(2), amount=Decimal("20.00")),
        LineItem(description="Red widget", quantity=Decimal(1), amount=Decimal("6.00")),
    ]
    assert mistakes_in(label, Found(got, flagged=True)) == {
        "invoice": "INV-1",
        "fields": {
            "invoice_number": {"printed": "INV-1", "read": "INV-7"},
            "tax": {"printed": None, "read": "1.00"},
        },
        "lines_printed": [["Red widget", "1", None, "5.00"]],
        "lines_read": [["Red widget", "1", None, "6.00"]],
        "flagged": True,
    }


def test_an_invoice_without_a_mistake_is_not_written_down():
    label = {"invoice_number": "INV-1", "line_items": []}
    assert mistakes_in(label, Found(invoice(invoice_number="INV-1"))) is None


def test_a_problem_on_the_page_that_nobody_was_told_about_is_a_mistake():
    label = {"invoice_number": "INV-1", "expected_issues": ["total_mismatch"]}
    unnoticed = {"invoice": "INV-1", "unnoticed": ["total_mismatch"]}
    assert mistakes_in(label, told(invoice_number="INV-1")) == unnoticed
    assert mistakes_in(label, told("low_confidence", invoice_number="INV-1", flagged=True)) is None


def test_invoices_that_are_absent_or_made_up_are_mistakes_too():
    assert mistakes_in({"invoice_number": "INV-1"}, None) == {"invoice": "INV-1", "absent": True}
    made_up = Found(invoice(invoice_number="INV-9"))
    assert mistakes_in(None, made_up) == {"invoice": "INV-9", "made_up": True}


def test_a_scoreboard_can_be_written_down():
    board = Scoreboard()
    label = {"document_type": "receipt", "total": "9.50", "expected_issues": ["total_mismatch"]}
    board.add_found(label, Found(invoice(total=Decimal("9.50")), flagged=True))
    board.add_found(None, Found(invoice()))
    assert board.described() == {
        "invoices": 1,
        "all_right": 1,
        "absent": 0,
        "made_up": 1,
        "fields": {"total": {"correct": 1}},
        "lines": {"printed": 0, "returned": 0, "right": 0},
        "looks": {
            "straight_through": 0,
            "caught": 1,
            "needless_looks": 0,
            "slipped_through": 0,
        },
        "problems": {"total_mismatch": {"expected": 1, "named": 0, "flagged": 1}},
    }
