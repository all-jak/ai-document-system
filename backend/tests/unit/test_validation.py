from datetime import date
from decimal import Decimal

import pytest

from docintel.domain.invoice import DocumentType, Evidence, Extracted, FieldStatus, Lookalike
from docintel.domain.validation import (
    KnownInvoice,
    Severity,
    needs_review,
    plain_amount,
    validate,
)
from tests.unit.builders import found, invoice, line, tax_line

TODAY = date(2026, 6, 1)


def check(subject, known=()):
    return validate(subject, known, today=TODAY)


def codes(issues):
    return {(issue.code, issue.field) for issue in issues}


def test_a_consistent_invoice_has_no_issues():
    assert check(invoice()) == []


@pytest.mark.parametrize("field", ["invoice_number", "invoice_date", "supplier_name", "total"])
def test_missing_essentials_are_errors(field):
    issues = check(invoice(**{field: None}))
    missing = [issue for issue in issues if issue.code == "missing_field"]
    assert [(issue.field, issue.severity) for issue in missing] == [(field, Severity.ERROR)]


def test_a_receipt_does_not_need_a_customer_or_a_number():
    receipt = invoice(DocumentType.RECEIPT, customer_name=None, invoice_number=None)
    assert not needs_review(check(receipt))


def test_an_untaxed_invoice_whose_lines_add_up_to_the_total_needs_no_review():
    untaxed = invoice(subtotal=None, tax=None, total=Decimal("100.00"))
    assert not needs_review(check(untaxed))


def test_total_that_does_not_equal_subtotal_plus_tax_is_an_error():
    issues = check(invoice(total=Decimal("100.00")))
    issue = next(issue for issue in issues if issue.code == "total_mismatch")
    assert (issue.field, issue.severity) == ("total", Severity.ERROR)
    assert (issue.expected, issue.actual) == ("110.00", "100.00")
    assert issue.message == "Subtotal plus tax is 110.00, but the total says 100.00."


def test_discount_and_shipping_are_part_of_the_total():
    adjusted = invoice(
        discount=found(Decimal("5.00")), shipping=found(Decimal("8.00")), total=Decimal("113.00")
    )
    assert check(adjusted) == []


CHARGES = {"discount": "5.00", "shipping": "8.00"}


def charged(*names, **amounts):
    """The lines come to 100.00 and the tax to 10.00."""
    values = {name: CHARGES[name] for name in names} | amounts
    return invoice(**{name: Decimal(amount) for name, amount in values.items()})


@pytest.mark.parametrize(
    ("names", "subtotal", "total"),
    [
        (["discount"], "95.00", "105.00"),
        (["shipping"], "108.00", "118.00"),
        (["discount", "shipping"], "95.00", "113.00"),
        (["discount", "shipping"], "108.00", "113.00"),
        (["discount", "shipping"], "103.00", "113.00"),
    ],
)
@pytest.mark.parametrize("lines", [None, []])
def test_a_subtotal_may_already_include_discount_and_shipping(names, subtotal, total, lines):
    included = charged(*names, subtotal=subtotal, total=total)
    if lines is not None:
        included.line_items = lines
    assert "total_mismatch" not in {issue.code for issue in check(included)}
    assert "line_sum_mismatch" not in {issue.code for issue in check(included)}


@pytest.mark.parametrize(
    ("name", "subtotal", "total"),
    [("shipping", "108.00", "126.00"), ("discount", "95.00", "100.00")],
)
def test_what_is_charged_twice_is_noticed(name, subtotal, total):
    twice = charged(name, subtotal=subtotal, total=total)
    assert codes(check(twice)) == {("line_sum_mismatch", "subtotal")}


def test_a_wrong_total_is_compared_with_the_charges_that_were_left():
    [issue] = check(charged("discount", subtotal="95.00", total="115.00"))
    assert (issue.code, issue.expected, issue.actual) == ("total_mismatch", "105.00", "115.00")
    assert issue.message == "Subtotal plus tax is 105.00, but the total says 115.00."


@pytest.mark.parametrize(
    "amounts",
    [
        {"subtotal": None, "tax": "20.00", "total": "120.00"},
        {"subtotal": None, "tax": "20.00", "shipping": "8.00", "total": "128.00"},
        {"subtotal": None, "tax": "16.67", "total": "100.00"},
        {"subtotal": None, "tax": None, "total": "100.00"},
        {"subtotal": "100.00", "tax": None, "total": "100.00"},
    ],
)
def test_a_missing_subtotal_or_tax_is_fine_if_the_rest_explains_the_total(amounts):
    values = {name: value and Decimal(value) for name, value in amounts.items()}
    issues = check(invoice(**values))
    assert not needs_review(issues)
    missing = {name for name, value in amounts.items() if value is None}
    assert codes(issues) == {("missing_field", name) for name in missing}


def test_a_missing_subtotal_matters_if_nothing_explains_the_total():
    issues = check(invoice(subtotal=None, tax=Decimal("20.00"), total=Decimal("150.00")))
    [missing] = [issue for issue in issues if issue.code == "missing_field"]
    assert (missing.field, missing.severity) == ("subtotal", Severity.WARNING)


def test_a_list_only_misses_what_it_has_a_column_for():
    absent = {"invoice_date": None, "tax": None, "total": None, "line_items": []}
    assert check(invoice(DocumentType.LEDGER_ENTRY, **absent)) == []
    gap = Extracted(evidence=Evidence(page=1, quote="", cell="C7"))
    empty = {**absent, "invoice_date": gap, "total": gap}
    assert [
        (issue.field, issue.severity)
        for issue in check(invoice(DocumentType.LEDGER_ENTRY, **empty))
    ] == [
        ("total", Severity.ERROR),
        ("invoice_date", Severity.WARNING),
    ]
    assert codes(check(invoice(DocumentType.LEDGER_ENTRY, invoice_number=None))) == {
        ("missing_field", "invoice_number")
    }


@pytest.mark.parametrize("subtotal", [Decimal("100.00"), None])
def test_a_list_may_have_net_and_gross_amounts_and_not_name_the_tax(subtotal):
    values = {"document_type": DocumentType.LEDGER_ENTRY, "subtotal": subtotal, "tax": None}
    assert check(invoice(**values, total=Decimal("120.00"))) == []
    for total in ("150.00", "90.00"):
        assert Severity.ERROR in {
            one.severity for one in check(invoice(**values, total=Decimal(total)))
        }
    gap = Extracted(evidence=Evidence(page=1, quote="", cell="F7"))
    empty = invoice(**{**values, "tax": gap}, total=Decimal("120.00"))
    assert Severity.ERROR in {one.severity for one in check(empty)}, "the list has a column for it"


def test_lines_need_an_amount_if_others_have_one():
    without = [line(amount=None), line(amount=None)]
    assert check(invoice(DocumentType.LEDGER_ENTRY, line_items=without)) == []
    issues = check(invoice(DocumentType.LEDGER_ENTRY, line_items=[line(), line(amount=None)]))
    assert codes(issues) == {("line_amount_missing", "line_items.1.amount")}
    assert codes(check(invoice(line_items=without))) == {
        ("line_amount_missing", "line_items.0.amount"),
        ("line_amount_missing", "line_items.1.amount"),
    }


@pytest.mark.parametrize("taxes", [{"tax_rate": "20"}, {"tax": "20.00"}])
def test_the_taxes_of_the_lines_explain_a_total_if_their_sum_is_not_printed(taxes):
    lines = [line(**taxes), line(quantity="1", tax_rate="5", amount="50.00")]
    for subtotal in (None, Decimal(150)):
        right = invoice(subtotal=subtotal, tax=None, total=Decimal("172.50"), line_items=lines)
        assert {issue.severity for issue in check(right)} == {Severity.INFO}
        wrong = invoice(subtotal=subtotal, tax=None, total=Decimal("182.50"), line_items=lines)
        assert Severity.ERROR in {issue.severity for issue in check(wrong)}


def test_lines_priced_with_tax_explain_the_total_as_well():
    lines = [line(tax_rate="20", amount="120.00"), line(quantity="1", tax_rate="5", amount="52.50")]
    right = invoice(subtotal=Decimal(150), tax=None, total=Decimal("172.50"), line_items=lines)
    assert {issue.severity for issue in check(right)} == {Severity.INFO}


@pytest.mark.parametrize("kind", [DocumentType.INVOICE, DocumentType.LEDGER_ENTRY])
def test_a_tax_that_only_the_lines_know_of_may_have_been_overlooked(kind):
    """The prices may include it, but then the subtotal should be less than the total."""
    amounts = {"subtotal": Decimal(100), "tax": None, "total": Decimal(100)}
    [issue] = check(invoice(kind, **amounts, line_items=[line(tax_rate="20")]))
    assert (issue.code, issue.field, issue.severity) == ("missing_field", "tax", Severity.WARNING)
    assert issue.message == "No tax was found, although the line items have one."
    for right in (
        invoice(kind, **amounts, line_items=[line(tax_rate="0")]),
        invoice(kind, **amounts | {"subtotal": None}, line_items=[line(tax_rate="20")]),
        invoice(DocumentType.RECEIPT, **amounts, line_items=[line(tax_rate="20")]),
    ):
        assert not needs_review(check(right))


@pytest.mark.parametrize(
    ("charge", "totals"),
    [("discount", ("108.00", "110.00")), ("shipping", ("130.00", "132.00"))],
)
def test_the_rates_of_the_lines_may_apply_to_discount_and_shipping(charge, totals):
    values = {"subtotal": Decimal(100), "tax": None, "line_items": [line(tax_rate="20")]}
    for total in totals:
        right = invoice(**values, **{charge: Decimal(10)}, total=Decimal(total))
        assert {issue.severity for issue in check(right)} == {Severity.INFO}
    between = sum(map(Decimal, totals)) / 2
    for total in ("140.00", between):
        wrong = invoice(**values, **{charge: Decimal(10)}, total=Decimal(total))
        assert ("total_mismatch", "total") in codes(check(wrong))


def test_the_prices_of_lines_without_an_amount_explain_the_total():
    lines = [line(tax_rate="20", amount=None), line(quantity="1", tax_rate="5", amount=None)]
    values = {"subtotal": Decimal(150), "tax": None, "line_items": lines}
    assert check(invoice(DocumentType.LEDGER_ENTRY, **values, total=Decimal("172.50"))) == []
    wrong = check(invoice(DocumentType.LEDGER_ENTRY, **values, total=Decimal("173.50")))
    assert codes(wrong) == {("total_mismatch", "total")}


@pytest.mark.parametrize(
    "amounts",
    [
        {"subtotal": "150.00", "tax": "30.00", "total": "180.00"},
        {"subtotal": "150.00", "tax": "30.00", "total": None},
        {"subtotal": None, "tax": "30.00", "total": "180.00"},
    ],
)
def test_lines_may_include_the_tax_that_is_only_stated_below(amounts):
    """The unit price is without and the amount with it."""
    values = {name: value and Decimal(value) for name, value in amounts.items()}
    lines = [line(amount="120.00"), line(quantity="1", amount="60.00")]
    assert "line_amount_mismatch" not in {
        one.code for one in check(invoice(**values, line_items=lines))
    }
    lines[1].amount = Decimal("61.00")
    [wrong] = [one for one in check(invoice(**values, line_items=lines)) if "amount" in one.code]
    assert wrong.message == "Line 2: 1 × 50.00 is 50.00, but the line says 61.00."


def test_a_rounding_cent_is_not_a_mismatch():
    assert check(invoice(total=Decimal("110.01"))) == []


def test_prices_that_already_include_tax_are_consistent():
    inclusive = invoice(
        DocumentType.RECEIPT,
        currency="IDR",
        subtotal=Decimal("60000"),
        tax=Decimal("5455"),
        total=Decimal("60000"),
        line_items=[line(quantity="1", unit_price="60000", amount="60000")],
    )
    assert not needs_review(check(inclusive))


def taxed(
    tax,
    *lines,
    subtotal="100.00",
    total=None,
    rates=None,
    document_type=DocumentType.INVOICE,
    **more,
):
    """An invoice of 100.00 before tax, unless it says something else."""
    amounts = {"subtotal": subtotal, "tax": tax, "total": total or Decimal(subtotal) + Decimal(tax)}
    amounts |= more
    return invoice(
        document_type,
        **{name: None if value is None else Decimal(value) for name, value in amounts.items()},
        line_items=list(lines) or None,
        tax_lines=[tax_line(*one) for one in rates or [("20", tax)]],
    )


def test_a_tax_that_fits_its_rate_is_right():
    assert check(taxed("20.00")) == []


def test_more_tax_than_the_rate_allows_is_an_error():
    [issue] = check(taxed("25.00"))
    assert (issue.code, issue.severity, issue.field) == ("tax_mismatch", Severity.ERROR, "tax")
    assert (issue.expected, issue.actual) == ("20.00", "25.00")
    assert issue.message == "20% of 100.00 is 20.00, but the tax says 25.00."


def test_less_tax_than_the_rate_makes_is_worth_a_look():
    [issue] = check(taxed("17.00"))
    assert (issue.code, issue.severity, issue.field) == ("low_tax", Severity.WARNING, "tax")
    assert issue.message == (
        "At the printed rate, the tax covers only 85.00 of 100.00. Please check whether the "
        "rest is free of tax."
    )


def test_a_line_without_tax_explains_why_there_is_less():
    chair, book = line("Chair", "1", "85.00", "85.00"), line("Book", "1", "15.00", "15.00")
    assert check(taxed("17.00", chair, book)) == []


def test_several_taxes_may_leave_something_unexplained():
    lines = [line("Chair", "1", "150.00", "150.00"), line("Tea", "1", "50.00", "50.00")]
    [issue] = check(
        taxed("23.00", *lines, subtotal="200.00", rates=[("20", "20.00"), ("5", "3.00")])
    )
    assert (issue.code, issue.severity, issue.field) == ("low_tax", Severity.WARNING, "tax")
    assert issue.message == (
        "At the printed rates, the tax covers only 160.00 of 200.00. Please check whether the "
        "rest is free of tax."
    )


def test_a_credit_note_may_have_negative_amounts():
    returned = [line(quantity="-2", amount="-100.00")]
    amounts = {"document_type": DocumentType.CREDIT_NOTE, "subtotal": "-100.00"}
    assert check(taxed("-20.00", *returned, **amounts)) == []
    [issue] = check(taxed("-25.00", *returned, **amounts))
    assert (issue.code, issue.severity) == ("tax_mismatch", Severity.ERROR)
    assert issue.message == "20% of -100.00 is -20.00, but the tax says -25.00."
    rated = [line(quantity="-2", amount="-100.00", tax_rate="20")]
    assert check(taxed("-20.00", *rated, **amounts)) == []
    [issue] = check(taxed("-25.00", *rated, **amounts))
    assert (issue.expected, issue.actual) == ("-20.00", "-25.00")


def credit(*lines, **amounts):
    values = {"subtotal": "100.00", "tax": "20.00", "total": "120.00"} | amounts
    return invoice(
        DocumentType.CREDIT_NOTE,
        line_items=list(lines) or [line()],
        tax_lines=[tax_line("20", values["tax"])],
        **{name: Decimal(value) for name, value in values.items()},
    )


@pytest.mark.parametrize(
    ("item", "amounts"),
    [
        ({"amount": "-100.00"}, {"subtotal": "-100.00", "tax": "-20.00", "total": "-120.00"}),
        ({"unit_price": "-50.00"}, {}),
        ({}, {"subtotal": "-100.00", "tax": "-20.00", "total": "-120.00"}),
        ({}, {"total": "-120.00"}),
        ({}, {"tax": "-20.00", "total": "-120.00"}),
        ({"amount": "-100.00"}, {}),
        ({"quantity": "-2", "amount": "-100.00"}, {"total": "-120.00"}),
        ({"tax_rate": "20"}, {"subtotal": "-100.00", "tax": "-20.00", "total": "-120.00"}),
        ({}, {"shipping": "-10.00", "subtotal": "-100.00", "tax": "-20.00", "total": "-130.00"}),
        ({}, {"shipping": "-10.00", "total": "110.00"}),
    ],
)
def test_a_credit_note_may_print_a_minus_or_leave_it_out(item, amounts):
    """What it is about is clear from its title, so amounts are compared by size."""
    assert check(credit(line(**item), **amounts)) == []


def test_a_wrong_credit_note_is_noticed_with_any_signs():
    assert codes(check(credit(total="-130.00"))) == {("total_mismatch", "total")}
    assert codes(check(credit(subtotal="-90.00", tax="-18.00", total="-108.00"))) == {
        ("line_sum_mismatch", "subtotal")
    }
    assert codes(
        check(credit(line(amount="-90.00"), subtotal="-90.00", tax="-18.00", total="108"))
    ) == {("line_amount_mismatch", "line_items.0.amount")}


def test_the_signs_of_an_invoice_do_matter():
    """Only the digits of a returned article are compared line by line."""
    assert codes(check(invoice(total=Decimal("-110.00")))) == {
        ("total_mismatch", "total"),
        ("negative_total", "total"),
    }
    assert codes(check(invoice(line_items=[line(amount="-100.00")]))) == {
        ("line_sum_mismatch", "subtotal")
    }


def test_shipping_and_discount_may_be_taxed_or_not():
    shipping = {"shipping": "10.00"}
    assert check(taxed("22.00", total="132.00", **shipping)) == []
    assert check(taxed("20.00", total="130.00", **shipping)) == []
    discount = {"discount": "10.00"}
    assert check(taxed("18.00", total="108.00", **discount)) == []
    assert check(taxed("20.00", total="110.00", **discount)) == []


@pytest.mark.parametrize(
    ("charge", "tax", "total", "covered"),
    [
        ({"shipping": "10.00"}, "21.00", "131.00", "105.00 of 110.00"),
        ({"discount": "10.00"}, "19.00", "109.00", "95.00 of 100.00"),
        ({"shipping": "10.00", "subtotal": None}, "21.00", "131.00", "105.00 of 110.00"),
    ],
)
def test_at_one_rate_a_charge_is_not_taxed_in_part(charge, tax, total, covered):
    [issue] = [one for one in check(taxed(tax, **{"total": total} | charge)) if "tax" in one.code]
    assert (issue.code, issue.severity) == ("low_tax", Severity.WARNING)
    assert issue.message.startswith(f"At the printed rate, the tax covers only {covered}. ")
    rated = check(taxed(tax, line(tax_rate="20"), **{"total": total} | charge))
    assert ("tax_mismatch", "tax") in codes(rated)


def test_shipping_may_be_split_between_the_rates_of_the_goods():
    goods = [line(quantity="1", unit_price="60", amount="60.00", tax_rate="20")]
    goods += [line(quantity="1", unit_price="40", amount="40.00", tax_rate="5")]
    amounts = {"shipping": "10.00", "total": "125.40", "rates": [(None, "15.40")]}
    assert check(taxed("15.40", *goods, **amounts)) == []


def test_every_rate_is_compared_with_its_own_tax():
    lines = [line("Chair", "1", "50.00", "50.00"), line("Tea", "1", "200.00", "200.00")]
    right = taxed("20.00", *lines, subtotal="250.00", rates=[("20", "10.00"), ("5", "10.00")])
    assert check(right) == []
    wrong = taxed("63.00", *lines, subtotal="250.00", rates=[("20", "53.00"), ("5", "10.00")])
    assert [issue.message for issue in check(wrong)] == [
        "20% of 250.00 is 50.00, but the tax says 53.00."
    ]


def test_taxes_on_top_of_each_other_all_apply_to_everything():
    assert check(taxed("18.00", rates=[("9", "9.00"), ("9", "9.00")])) == []
    assert check(taxed("14.98", rates=[("5", "5.00"), ("9.975", "9.98")])) == []


def test_a_rate_may_be_rounded_for_print():
    """8.875 % is printed as 8.9 %."""
    assert check(taxed("8.88", rates=[("8.9", "8.88")])) == []
    assert codes(check(taxed("8.99", rates=[("8.9", "8.99")]))) == {("tax_mismatch", "tax")}


def test_expected_amounts_have_the_decimals_of_the_currency():
    dinars = {"currency": "BHD", "line_items": [line(unit_price="35.375", amount="70.75")]}
    amounts = {"subtotal": Decimal("70.750"), "tax": Decimal("8.500"), "total": Decimal("79.250")}
    [issue] = check(invoice(**dinars, **amounts, tax_lines=[tax_line("10", "8.500")]))
    assert issue.message == "10% of 70.75 is 7.075, but the tax says 8.50."
    assert issue.expected == "7.075"


def test_a_rounded_cent_per_line_is_no_wrong_tax():
    lines = [line(f"Screw {number}", "1", "0.03", "0.03") for number in range(10)]
    assert check(taxed("0.10", *lines, subtotal="0.30")) == []


def test_the_rates_of_the_lines_tell_the_tax_as_well():
    lines = [line(tax_rate="20", amount="80.00", quantity=None), line(tax_rate="0", quantity=None)]
    amounts = {"subtotal": "180.00", "rates": [(None, "16.00")]}
    assert check(taxed("16.00", *lines, **amounts)) == []
    for tax in ("36.00", "11.00"):
        [issue] = check(taxed(tax, *lines, **amounts))
        assert (issue.code, issue.severity) == ("tax_mismatch", Severity.ERROR)
        assert (issue.expected, issue.actual) == ("16.00", tax)
        assert issue.message == (
            f"By the rates of the line items it is 16.00, but the tax says {tax}."
        )


def test_the_taxes_of_the_lines_add_up_to_the_tax():
    lines = [line(tax="20.00"), line(quantity="1", amount="50.00", tax="2.50")]
    amounts = {"subtotal": "150.00", "rates": [(None, None)]}
    assert check(taxed("22.50", *lines, **amounts)) == []
    [issue] = check(taxed("25.00", *lines, **amounts))
    assert issue.message == ("The taxes of the line items add up to 22.50, but the tax says 25.00.")


@pytest.mark.parametrize("rounding", ["-0.50", "0.50"])
def test_a_rounding_of_the_total_is_not_taxed(rounding):
    total = str(Decimal("120.00") + Decimal(rounding))
    amounts = {"shipping": rounding, "total": total, "rates": [(None, "20.00")]}
    assert check(taxed("20.00", line(tax_rate="20"), **amounts)) == []


def test_lines_priced_with_tax_tell_it_too():
    gross = [line(tax_rate="20", unit_price="60.00", amount="120.00")]
    assert check(taxed("20.00", *gross, rates=[(None, "20.00")])) == []


def test_a_rate_proves_that_the_prices_include_the_tax():
    """On a till receipt as well as on an invoice."""
    included = [line(unit_price="60.00", amount="120.00")]
    prices = {"subtotal": "120.00", "total": "120.00"}
    assert check(taxed("20.00", *included, **prices)) == []
    assert check(taxed("20.00", *included, **prices, rates=[(None, "20.00", True)])) == []
    unsaid = check(taxed("20.00", *included, **prices, rates=[(None, "20.00")]))
    assert codes(unsaid) == {("total_mismatch", "total")}
    forgotten = check(taxed("24.00", *included, **prices))
    assert codes(forgotten) == {("total_mismatch", "total")}


def test_without_a_subtotal_the_total_tells_what_was_taxed():
    amounts = {"subtotal": None, "rates": [("20", "20.00", True)]}
    included = [line(unit_price="60.00", amount="120.00")]
    assert "tax_mismatch" not in {
        issue.code for issue in check(taxed("20.00", *included, total="120.00", **amounts))
    }
    wrong = check(taxed("25.00", *included, total="120.00", **amounts | {"rates": [("20", "25")]}))
    assert ("tax_mismatch", "tax") in codes(wrong)


def test_a_corrected_tax_is_compared_with_the_printed_rate():
    corrected = Extracted(value=Decimal("20.00"), status=FieldStatus.CORRECTED, confidence=1)
    right = taxed("25.00")
    right.tax, right.total = corrected, found(Decimal("120.00"))
    assert check(right) == []
    several = taxed("30.00", rates=[("20", "25.00"), ("5", "5.00")])
    several.tax = corrected.model_copy(update={"value": Decimal("25.00")})
    several.total = found(Decimal("125.00"))
    assert check(several) == [], "nobody can tell which of the two was corrected"


def test_line_items_that_do_not_add_up_to_the_subtotal_are_an_error():
    issues = check(invoice(line_items=[line(), line(quantity="1", unit_price="7", amount="7")]))
    issue = next(issue for issue in issues if issue.code == "line_sum_mismatch")
    assert (issue.expected, issue.actual) == ("107.00", "100.00")


def test_line_items_priced_with_tax_may_add_up_to_the_total():
    assert check(invoice(line_items=[line(unit_price="55.00", amount="110.00")])) == []


def test_a_wrong_line_multiplication_names_the_line():
    issues = check(invoice(line_items=[line(quantity="3")]))
    assert codes(issues) == {("line_amount_mismatch", "line_items.0.amount")}
    assert issues[0].message == "Line 1: 3 × 50.00 is 150.00, but the line says 100.00."


@pytest.mark.parametrize(
    "cells",
    [
        {"discount_rate": "10", "amount": "90.00"},
        {"discount": "10.00", "amount": "90.00"},
        {"discount": "10.00", "discount_rate": "10", "amount": "90.00"},
        {"discount": "0.00", "amount": "100.00"},
        {"quantity": "-2", "discount": "10.00", "amount": "-90.00"},
        {"tax_rate": "20", "amount": "120.00"},
        {"tax": "20.00", "amount": "120.00"},
        {"tax": "20.00", "tax_rate": "20", "amount": "100.00"},
        {"discount_rate": "10", "tax_rate": "20", "amount": "108.00"},
        {"discount": "10.00", "tax": "18.00", "amount": "108.00"},
        {"discount_rate": "33.3", "amount": "66.67"},
    ],
)
def test_a_line_may_have_a_discount_and_a_tax_of_its_own(cells):
    """Whether they are printed as amounts or in percent, and with or without the tax."""
    amounts = {"subtotal": None, "tax": None, "total": None}
    issues = check(invoice(line_items=[line(**cells)], **amounts))
    assert "line_amount_mismatch" not in {issue.code for issue in issues}


@pytest.mark.parametrize(
    ("cells", "sum_of_line"),
    [
        ({"discount_rate": "10"}, "2 × 50.00 less 10% is 90.00"),
        ({"discount_rate": "12.5"}, "2 × 50.00 less 12.5% is 87.50"),
        ({"discount": "10.00"}, "2 × 50.00 less 10.00 is 90.00"),
        ({"tax": "20.00"}, "2 × 50.00 is 100.00"),
    ],
)
def test_a_wrong_line_says_what_it_should_come_to(cells, sum_of_line):
    """Also if a discount is printed but was not taken off."""
    [issue] = _wrong_lines(line(amount="130.00", **cells))
    assert issue.message == f"Line 1: {sum_of_line}, but the line says 130.00."
    if "discount" in "".join(cells):
        [forgotten] = _wrong_lines(line(**cells))
        assert forgotten.message == f"Line 1: {sum_of_line}, but the line says 100.00."
        assert forgotten.expected == sum_of_line.split()[-1]


def _wrong_lines(*lines, **amounts):
    issues = check(invoice(line_items=list(lines), **amounts))
    return [issue for issue in issues if issue.code == "line_amount_mismatch"]


def test_what_the_lines_are_reduced_by_may_be_taken_off_below_them():
    reduced = invoice(
        line_items=[line(discount_rate="10")],
        **{name: Decimal(value) for name, value in TAKEN_OFF_BELOW.items()},
    )
    assert check(reduced) == []


TAKEN_OFF_BELOW = {"subtotal": "100.00", "discount": "10.00", "tax": "9.00", "total": "99.00"}


def test_unit_prices_rounded_for_print_are_tolerated():
    assert (
        check(invoice(line_items=[line(quantity="3", unit_price="33.33", amount="100.00")])) == []
    )


def test_the_rate_of_the_tax_below_excuses_no_wrong_amount_in_a_line():
    """Ten too much in a line of 31,605.00 is less than what 9.5 % may be rounded by."""
    wrong = invoice(
        line_items=[line(quantity="25", unit_price="1264.20", amount="31615.00")],
        tax_lines=[tax_line("9.5", "3003.43")],
        subtotal=Decimal("31615.00"),
        tax=Decimal("3003.43"),
        total=Decimal("34618.43"),
    )
    assert codes(check(wrong)) == {("line_amount_mismatch", "line_items.0.amount")}


def test_a_line_contains_no_tax_that_is_added_below():
    """One times 105.91 with 9.5 % is nearly 115.91, but the lines and the tax are the total."""
    lines = [
        line(quantity="1", unit_price="105.91", amount="115.91"),
        line(quantity="2", unit_price="249.24", amount="498.48"),
    ]
    amounts = {"subtotal": "614.39", "tax": "58.37", "total": "672.76"}
    decimals = {name: Decimal(amount) for name, amount in amounts.items()}
    wrong = invoice(line_items=lines, tax_lines=[tax_line("9.5", "58.37")], **decimals)
    assert codes(check(wrong)) == {("line_amount_mismatch", "line_items.0.amount")}
    unnamed = invoice(line_items=lines, **decimals | {"tax": None})
    assert ("line_amount_mismatch", "line_items.0.amount") in codes(check(unnamed))
    reduced = decimals | {"discount": Decimal("14.39"), "tax": Decimal(57), "total": Decimal(657)}
    wrong = invoice(line_items=lines, tax_lines=[tax_line("9.5", "57.00")], **reduced)
    assert codes(check(wrong)) == {("line_amount_mismatch", "line_items.0.amount")}


def test_a_number_that_cannot_be_read_is_reported_with_what_was_printed():
    unreadable = Extracted(
        value=None,
        status=FieldStatus.INVALID,
        confidence=0.4,
        evidence=Evidence(page=1, quote="11O.O0"),
    )
    issues = check(invoice(total=unreadable))
    issue = next(issue for issue in issues if issue.field == "total")
    assert (issue.code, issue.severity) == ("invalid_value", Severity.ERROR)
    assert "11O.O0" in issue.message


def test_a_value_that_is_not_in_the_document_is_reported_not_trusted():
    rejected = Extracted(value=None, status=FieldStatus.REJECTED, confidence=0, note="Initech")
    issues = check(invoice(supplier_name=rejected))
    assert ("ungrounded_value", "supplier_name") in codes(issues)
    assert ("missing_field", "supplier_name") not in codes(issues)


def test_uncertain_and_low_confidence_values_ask_for_review():
    uncertain = Extracted(
        value=date(2026, 4, 3),
        status=FieldStatus.UNCERTAIN,
        confidence=0.5,
        evidence=Evidence(page=1, quote="03/04/2026"),
        note="Could be 3 April or 4 March 2026.",
    )
    issues = check(invoice(invoice_date=uncertain, supplier_name=found("Acme", confidence=0.4)))
    assert codes(issues) == {
        ("uncertain_value", "invoice_date"),
        ("low_confidence", "supplier_name"),
    }
    assert needs_review(issues)


def test_what_was_hard_to_read_is_said_once_for_all_lines():
    faint = Extracted(value="Acne", status=FieldStatus.UNCERTAIN, confidence=0.5)
    clear, doubtful = line(), line()
    doubtful.status = {"amount": FieldStatus.UNCERTAIN, "description": FieldStatus.UNCERTAIN}
    settled = line()
    settled.status = {"amount": FieldStatus.CORRECTED}

    def issues(*lines):
        total = 100 * len(lines)
        amounts = {"subtotal": Decimal(total), "total": Decimal(total + 10)}
        found = check(invoice(supplier_name=faint, line_items=list(lines), **amounts))
        return [(issue.code, issue.field, issue.message) for issue in found]

    supplier = (
        "uncertain_value",
        "supplier_name",
        "The supplier name was hard to read. Please check it.",
    )
    assert issues(clear, settled) == [supplier]
    assert issues(clear, doubtful) == [
        supplier,
        (
            "uncertain_value",
            "line_items.1.description",
            "Line 2 was hard to read. Please compare it with the page.",
        ),
    ]
    assert issues(doubtful, clear, doubtful, doubtful)[1][1:] == (
        "line_items.0.description",
        "3 lines were hard to read. Please compare them with the page.",
    )


def test_why_a_line_may_be_wrong_is_said_with_the_line():
    def doubtful(note):
        return line().model_copy(update={"status": {"amount": FieldStatus.UNCERTAIN}, "note": note})

    def messages(*lines):
        total = 100 * len(lines)
        amounts = {"subtotal": Decimal(total), "total": Decimal(total + 10)}
        return [issue.message for issue in check(invoice(line_items=list(lines), **amounts))]

    crossed_out, stamped = doubtful("It is crossed out."), doubtful("A stamp covers it.")
    settled = crossed_out.model_copy(update={"status": {"amount": FieldStatus.CORRECTED}})
    assert messages(line(), crossed_out) == ["Line 2: It is crossed out."]
    assert messages(crossed_out, stamped, crossed_out, settled, doubtful(None)) == [
        "Lines 1 and 3: It is crossed out.",
        "Line 2: A stamp covers it.",
        "Line 5 was hard to read. Please compare it with the page.",
    ]
    assert messages(*(doubtful(f"Unclear print: “{number}”.") for number in range(9))) == [
        "9 lines were hard to read. Please compare them with the page."
    ]


@pytest.mark.parametrize("status", [FieldStatus.REJECTED, FieldStatus.INVALID])
def test_an_amount_that_was_not_kept_is_not_said_to_be_missing_as_well(status):
    note = "“90.00” was suggested as the amount, but it is not printed there."
    withheld = line(amount=None).model_copy(update={"status": {"amount": status}, "note": note})
    amounts = {"subtotal": Decimal(200), "total": Decimal(210)}
    [issue] = check(invoice(line_items=[line(), withheld], **amounts))
    assert (issue.code, issue.field) == ("uncertain_value", "line_items.1.amount")
    assert issue.message == f"Line 2: {note}"


def test_a_corrected_value_is_trusted():
    corrected = Extracted(value="Acme", status=FieldStatus.CORRECTED, confidence=1.0)
    assert check(invoice(supplier_name=corrected)) == []


def test_impossible_dates_and_odd_amounts_are_flagged():
    odd = invoice(invoice_date=date(2027, 1, 1), tax=Decimal("60.00"), total=Decimal("160.00"))
    assert codes(check(odd)) == {("future_date", "invoice_date"), ("unusual_tax", "tax")}


@pytest.mark.parametrize(
    ("supplier", "customer"),
    [("Acme Trading Ltd", "Acme Trading Ltd"), ("ACME TRADING", "Acme Trading Ltd")],
)
def test_nobody_sends_an_invoice_to_himself(supplier, customer):
    [issue] = check(invoice(supplier_name=supplier, customer_name=customer))
    assert (issue.code, issue.field, issue.severity) == (
        "same_company",
        "customer_name",
        Severity.WARNING,
    )
    assert issue.message == (
        f"“{customer}” is both the supplier and the customer. Please check who sent the invoice."
    )


@pytest.mark.parametrize(
    ("like", "message"),
    [
        (Lookalike.QUOTATION, "This looks like a quotation, not an invoice."),
        (Lookalike.ORDER_CONFIRMATION, "This looks like an order confirmation, not an invoice."),
        (
            Lookalike.PRO_FORMA,
            "This looks like a pro forma invoice. The final one usually follows.",
        ),
        (Lookalike.DRAFT, "This is marked as a draft."),
        (Lookalike.CANCELLED, "This is marked as cancelled."),
        (Lookalike.OTHER, "This does not look like an invoice."),
        (
            Lookalike.CORRECTION,
            "This corrects an earlier invoice. Please check whether it replaces it or gives "
            "money back, and choose the type.",
        ),
    ],
)
def test_what_only_looks_like_an_invoice_is_sent_to_a_person(like, message):
    [issue] = check(invoice(looks_like=like))
    assert (issue.code, issue.field, issue.severity) == (
        "not_an_invoice",
        "document_type",
        Severity.WARNING,
    )
    assert issue.message == message


@pytest.mark.parametrize(
    ("others", "message"),
    [
        (
            ["INV-2"],
            "There is another document on the page that was not read: “INV-2”. Type it in, or "
            "upload it as a file of its own.",
        ),
        (
            ["INV-2", "Corner Café, 4.20"],
            "There are 2 more documents on the page that were not read: “INV-2” and “Corner Café, "
            "4.20”. Type them in, or upload them as files of their own.",
        ),
    ],
)
def test_a_document_beside_the_one_that_was_read_is_told_to_a_person(others, message):
    one = invoice()
    one.other_documents = others
    [issue] = check(one)
    assert (issue.code, issue.field, issue.severity) == ("other_documents", None, Severity.WARNING)
    assert issue.message == message


def test_every_lookalike_has_words_of_its_own():
    messages = {check(invoice(looks_like=like))[0].message for like in Lookalike}
    assert len(messages) == len(Lookalike)


def test_a_correction_with_a_minus_gives_money_back_for_certain():
    amounts = {"subtotal": Decimal("-100.00"), "tax": Decimal("-10.00")}
    correction = invoice(
        DocumentType.CREDIT_NOTE,
        **amounts,
        total=Decimal("-110.00"),
        line_items=[line(amount="-100.00", quantity=None, unit_price=None)],
        looks_like=Lookalike.CORRECTION,
    )
    assert check(correction) == []


def test_companies_of_one_group_send_each_other_invoices():
    assert check(invoice(supplier_name="Acme Ltd", customer_name="Acme GmbH")) == []


def test_what_a_list_says_about_its_companies_is_no_mistake_of_reading():
    entry = invoice(DocumentType.LEDGER_ENTRY, supplier_name="Acme", customer_name="Acme")
    assert check(entry) == []


def test_an_old_date_is_only_doubtful_if_its_year_was_printed_with_two_digits():
    """26/05/03 is a day of 2026 in East Asia and one of 2003 elsewhere."""

    def old(quote):
        [issue] = check(invoice(invoice_date=found(date(2003, 5, 26), quote=quote)))
        assert issue.code == "old_date"
        return issue.severity, issue.message

    assert old("26/05/03") == (
        Severity.WARNING,
        "“26/05/03” was read as 26 May 2003. Please check which part is the year.",
    )
    assert old("26/05/2003") == (
        Severity.INFO,
        "The invoice is dated 26 May 2003, more than ten years ago.",
    )
    typed = found(date(2003, 5, 26), quote="26/05/03")
    typed.status = FieldStatus.CORRECTED
    assert [issue.severity for issue in check(invoice(invoice_date=typed))] == [Severity.INFO]


def test_a_negative_total_is_only_normal_on_a_credit_note():
    negative = {
        "subtotal": Decimal("-100.00"),
        "tax": Decimal("-10.00"),
        "total": Decimal("-110.00"),
        "line_items": [line(quantity="-2", amount="-100.00")],
    }
    assert ("negative_total", "total") in codes(check(invoice(**negative)))
    assert check(invoice(DocumentType.CREDIT_NOTE, **negative)) == []


def test_a_list_may_state_another_total_in_a_row_below():
    one = invoice(DocumentType.LEDGER_ENTRY)
    one.other_totals = [found(Decimal("121.00")), found(Decimal("12.00"))]
    for cell, other in zip(("H3", "H4"), one.other_totals, strict=True):
        other.evidence = Evidence(page=1, quote=str(other.value), cell=cell)
    [issue] = check(one)
    assert (issue.code, issue.severity, issue.field) == ("other_total", Severity.WARNING, "total")
    assert issue.message == (
        "Cells H3 and H4 state other totals (121.00 and 12.00). Please check which one is right."
    )
    one.other_totals.pop()
    assert check(one)[0].message == (
        "Cell H3 states another total (121.00). Please check which one is right."
    )


def test_a_total_that_was_corrected_to_the_one_of_another_row_is_no_other_total():
    paper = [line(quantity="1", unit_price="17.49", amount="17.49")]
    fixed = invoice(subtotal=None, tax=None, total=Decimal("17.49"), line_items=paper)
    fixed.other_totals = [found(Decimal("17.49"))]
    assert "other_total" not in {issue.code for issue in check(fixed)}


def known(**overrides):
    values = {
        "record_id": "r1",
        "label": "march.pdf",
        "invoice_number": "INV 1001",
        "supplier_name": "ACME TRADING LIMITED",
        "invoice_date": date(2026, 3, 14),
        "total": Decimal("110.00"),
    }
    return KnownInvoice(**{**values, **overrides})


def test_the_same_number_from_the_same_supplier_is_a_duplicate():
    issues = check(invoice(), [known()])
    assert codes(issues) == {("duplicate_invoice", "invoice_number")}
    assert issues[0].severity is Severity.ERROR
    assert issues[0].related_record_id == "r1"
    assert "march.pdf" in issues[0].message


def test_the_same_number_from_another_supplier_is_not_a_duplicate():
    other = known(supplier_name="Initech Inc", total=Decimal("99.00"))
    assert check(invoice(), [other]) == []


def test_same_supplier_date_and_total_under_another_number_is_suspicious():
    issues = check(invoice(), [known(invoice_number="INV-1001-B")])
    assert codes(issues) == {("possible_duplicate", "invoice_number")}
    assert issues[0].severity is Severity.WARNING


@pytest.mark.parametrize("agrees", ["total", "invoice_date"])
def test_a_shorter_name_on_one_copy_does_not_hide_a_duplicate(agrees):
    others = {"total": Decimal("99.00"), "invoice_date": date(2026, 1, 1)}
    del others[agrees]
    issues = check(invoice(), [known(supplier_name="Acme", **others)])
    assert codes(issues) == {("duplicate_invoice", "invoice_number")}


def test_a_shorter_name_is_not_enough_if_nothing_else_agrees():
    other = known(supplier_name="Acme", total=Decimal("99.00"), invoice_date=date(2026, 1, 1))
    assert check(invoice(), [other]) == []


def test_a_shorter_name_with_the_same_date_and_total_is_suspicious():
    issues = check(invoice(), [known(supplier_name="Acme", invoice_number="INV-7")])
    assert codes(issues) == {("possible_duplicate", "invoice_number")}


def test_the_same_number_date_and_total_under_another_name_are_suspicious():
    """One copy may show the brand, and the other one the company behind it."""
    issues = check(invoice(), [known(supplier_name="Initech Inc")])
    assert codes(issues) == {("possible_duplicate", "invoice_number")}
    assert issues[0].message == (
        "march.pdf has the same number, date and total, but the supplier is Initech Inc."
    )


def test_a_recurring_invoice_is_not_a_duplicate():
    last_month = known(invoice_number="INV-0901", invoice_date=date(2026, 2, 14))
    assert check(invoice(), [last_month]) == []


def test_whole_amounts_in_an_unknown_currency_may_be_rounded_to_one():
    """Receipts in yen or rupiah often name no currency and never print decimals."""
    receipt = invoice(
        currency=None,
        line_items=[],
        document_type=DocumentType.RECEIPT,
        subtotal=Decimal("45455"),
        tax=Decimal("4546"),
        total=Decimal("50000"),
    )
    assert "total_mismatch" not in {code for code, _ in codes(validate(receipt, today=TODAY))}


def test_a_unit_too_much_is_wrong_when_the_currency_has_cents():
    wrong = invoice(subtotal=Decimal("100"), tax=Decimal("10"), total=Decimal("111"), line_items=[])
    assert "total_mismatch" in {code for code, _ in codes(validate(wrong, today=TODAY))}


@pytest.mark.parametrize(
    ("stored", "shown"),
    [("10.0000", "10.00"), ("0.1250", "0.125"), ("1000", "1000.00"), ("1E+3", "1000.00")],
)
def test_amounts_are_shown_without_the_zeros_of_the_database(stored, shown):
    assert plain_amount(Decimal(stored)) == shown
