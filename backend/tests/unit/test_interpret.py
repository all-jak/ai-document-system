from datetime import date
from decimal import Decimal

import pytest

from docintel.domain.dates import Order
from docintel.domain.invoice import DocumentType, FieldStatus
from docintel.extraction.interpret import INFERRED, UNCLEAR, interpret
from docintel.extraction.readings import RawInvoice, RawLine, RawTax, Reading
from docintel.pipeline.layout import Page, PageSource, Word

FOUND, UNCERTAIN, INVALID = FieldStatus.FOUND, FieldStatus.UNCERTAIN, FieldStatus.INVALID
REJECTED = FieldStatus.REJECTED


def page(*lines: str, source: PageSource = PageSource.TEXT) -> Page:
    words = [
        Word(text, 0.05 * column, 0.02 * row, 0.05 * column + 0.04, 0.02 * row + 0.015)
        for row, line in enumerate(lines)
        for column, text in enumerate(line.split())
    ]
    return Page(1, 600, 800, source, words)


def scanned(certainty: float = 0.99) -> Page:
    words = [Word("TOTAL", 0.1, 0.1, 0.2, 0.12), Word("$9.50", 0.3, 0.1, 0.4, 0.12)]
    return Page(1, 600, 800, PageSource.OCR, words, ocr_confidence=certainty)


def read(text: str, **extra) -> Reading:
    return Reading(text=text, page=1, box=(0.1, 0.2, 0.3, 0.22), **extra)


def taxed(amount: str, rate: str | None = None, **extra) -> RawTax:
    return RawTax(read(amount), read(rate) if rate else None, **extra)


def only_line(source: PageSource = PageSource.TEXT, **cells):
    [item] = interpret(RawInvoice(lines=[RawLine(**cells)]), [page("x", source=source)]).line_items
    return item


# --- Amounts -----------------------------------------------------------------------


def test_amounts_use_the_decimal_mark_the_document_uses():
    raw = RawInvoice(total=read("1.234"), subtotal=read("1.037,82"), taxes=(taxed("196,18"),))
    invoice = interpret(raw, [page("Summe 1.037,82")])
    assert invoice.total.value == Decimal(1234)
    assert invoice.subtotal.value == Decimal("1037.82")
    assert invoice.total.status is FOUND


@pytest.mark.parametrize(
    ("sign", "code", "amounts", "total"),
    [
        ("BHD", "BHD", ("70.750", "7.075", "77.825"), "77.825"),
        ("KWD", "KWD", ("1,070.750", "107.075", "1,177.825"), "1177.825"),
        ("OMR", "OMR", ("1.070,750", "107,075", "1.177,825"), "1177.825"),
        ("TND", "TND", ("70,750", "7,075", "77,825"), "77.825"),
        ("Rp", "IDR", ("45.000", "4.500", "49.500"), "49500"),
        ("¥", "JPY", ("45,000", "4,500", "49,500"), "49500"),
        ("€", "EUR", ("45.000", "4.500", "49.500"), "49500"),
    ],
)
def test_the_currency_tells_whether_three_digits_are_decimals(sign, code, amounts, total):
    subtotal, tax, whole = amounts
    raw = RawInvoice(
        currency=read(sign),
        currency_code=code,
        subtotal=read(subtotal),
        taxes=(taxed(tax),),
        total=read(whole),
    )
    invoice = interpret(raw, [page(*amounts, "14.35")])  # the time
    assert invoice.total.value == Decimal(total)
    assert invoice.subtotal.value + invoice.tax.value == invoice.total.value


def test_quantities_tell_the_decimal_mark_only_if_no_amount_does():
    hours = RawLine(quantity=read("1,5"), amount=read("1.200"))
    assert interpret(RawInvoice(lines=[hours]), [page("x")]).line_items[0].amount == 1200
    raw = RawInvoice(lines=[hours], total=read("1.20"))
    assert interpret(raw, [page("x")]).line_items[0].amount == Decimal("1.2")


def test_other_documents_on_the_page_are_passed_on():
    assert interpret(RawInvoice(other_documents=("INV-78",)), []).other_documents == ["INV-78"]


def test_every_value_keeps_where_it_was_read():
    invoice = interpret(RawInvoice(total=read("£9.50", confidence=0.8)), [page("Total £9.50")])
    assert invoice.total.confidence == 0.8
    assert invoice.total.evidence.quote == "£9.50"
    assert invoice.total.evidence.box == (0.1, 0.2, 0.3, 0.22)


def test_amounts_may_carry_the_sign_that_the_document_has_for_its_currency():
    raw = RawInvoice(
        currency=read("Taler"),
        currency_code="EUR",
        subtotal=read("Taler 12.700"),
        total=read("12.745,50 Taler"),
        lines=[RawLine(amount=read("12.700 Taler"))],
    )
    invoice = interpret(raw, [page("x")])
    assert (invoice.subtotal.value, invoice.subtotal.status) == (Decimal(12700), FOUND)
    assert (invoice.total.value, invoice.total.status) == (Decimal("12745.50"), FOUND)
    assert (invoice.line_items[0].amount, invoice.line_items[0].status) == (Decimal(12700), {})


def test_an_amount_with_other_words_is_in_doubt_until_a_sum_proves_it():
    alone = interpret(RawInvoice(total=read("Due 120.00")), [page("x")]).total
    assert (alone.value, alone.status) == (Decimal("120.00"), UNCERTAIN)
    assert alone.note == "“Due 120.00” was read as 120.00. Please check it."

    raw = RawInvoice(subtotal=read("100.00"), taxes=(taxed("20.00"),), total=read("Due 120.00"))
    assert interpret(raw, [page("x")]).total.status is FOUND


def test_an_amount_with_one_mark_for_everything_is_in_doubt_until_a_sum_proves_it():
    """In a blurred picture OCR takes commas for dots."""
    total = {"total": read("$12.105.71")}
    raw = RawInvoice(subtotal=read("$10.526.70"), taxes=(taxed("$1.579.01"),), **total)
    invoice = interpret(raw, [scanned()])
    assert (invoice.subtotal.value, invoice.subtotal.status) == (Decimal("10526.70"), FOUND)
    assert (invoice.tax.value, invoice.tax.status) == (Decimal("1579.01"), FOUND)

    alone = interpret(RawInvoice(**total), [scanned()]).total
    assert (alone.value, alone.status) == (Decimal("12105.71"), UNCERTAIN)
    assert alone.note == "“$12.105.71” was read as 12105.71. Please check it."


@pytest.mark.parametrize("text", ["3 items", "see note 3", "Due -Foo 120.00", "2 x 60.00 net"])
def test_a_number_among_words_is_not_taken_for_an_amount(text):
    total = interpret(RawInvoice(total=read(text)), [page("x")]).total
    assert (total.value, total.status) == (None, INVALID)


def test_words_beside_an_amount_of_a_line_are_told_with_the_line():
    item = only_line(amount=read("Due 120.00"))
    assert (item.amount, item.status) == (Decimal("120.00"), {"amount": UNCERTAIN})
    assert item.note == "“Due 120.00” was read as 120.00. Please check it."


def test_text_that_is_not_an_amount_is_invalid_and_kept_as_evidence():
    field = interpret(RawInvoice(total=read("12.34.56,7")), [page("x")]).total
    assert (field.value, field.status) == (None, INVALID)
    assert field.evidence.quote == "12.34.56,7"


def test_what_was_not_found_is_missing():
    invoice = interpret(RawInvoice(), [page("Hello")])
    for name in ("invoice_number", "invoice_date", "currency", "tax", "total"):
        field = getattr(invoice, name)
        assert (field.value, field.status) == (None, FieldStatus.MISSING)
    assert invoice.line_items == []


def test_a_suggestion_absent_from_the_document_is_withheld():
    raw = RawInvoice(rejected={"supplier_name": "Imaginary Ltd", "tax": "7.00"})
    invoice = interpret(raw, [page("Hello")])
    for field, suggestion in ((invoice.supplier_name, "Imaginary Ltd"), (invoice.tax, "7.00")):
        assert (field.value, field.status) == (None, FieldStatus.REJECTED)
        assert field.note == suggestion


def test_the_document_type_is_kept():
    raw = RawInvoice(document_type=DocumentType.CREDIT_NOTE, total=read("-10.00"))
    invoice = interpret(raw, [page("x")])
    assert invoice.document_type is DocumentType.CREDIT_NOTE
    assert invoice.total.value == Decimal(-10)


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Acme Ltd,", "Acme Ltd"),
        ("  Acme   Ltd ", "Acme Ltd"),
        ("Acme Inc.", "Acme Inc."),
        (": Acme", "Acme"),
    ],
)
def test_names_are_tidied_but_not_rewritten(text, name):
    assert interpret(RawInvoice(supplier_name=read(text)), [page("x")]).supplier_name.value == name


# --- Currency ----------------------------------------------------------------------


def currency(text: str, code: str | None, **extra):
    raw = RawInvoice(currency=read(text, **extra), currency_code=code)
    return interpret(raw, [page("x")]).currency


@pytest.mark.parametrize(
    ("text", "code"), [("€", "EUR"), ("Total in CHF:", "CHF"), ("A$", "AUD"), ("Euro", "EUR")]
)
def test_a_sign_with_one_meaning_is_a_plain_fact(text, code):
    field = currency(text, code)
    assert (field.value, field.status, field.confidence, field.note) == (code, FOUND, 1, None)


@pytest.mark.parametrize(("text", "code"), [("$", "AUD"), ("kr", "SEK"), ("Dollars", "USD")])
def test_what_the_print_leaves_open_is_told(text, code):
    field = currency(text, code)
    assert (field.value, field.status, field.confidence) == (code, FOUND, INFERRED)
    assert field.note == f"“{text}” was read as {code}."


def test_a_currency_that_contradicts_the_print_is_left_to_a_person():
    field = currency("€", "USD")
    assert (field.value, field.status) == ("EUR", UNCERTAIN)
    assert field.note == "“€” is printed, but USD was suggested."


@pytest.mark.parametrize(("text", "code"), [("Ngultrum", "BTN"), ("Total", "USD")])
def test_a_word_that_is_not_known_for_a_currency_is_checked_by_a_person(text, code):
    field = currency(text, code)
    assert (field.value, field.status) == (code, UNCERTAIN)
    assert field.note == f"“{text}” was read as {code}. Please check it."


@pytest.mark.parametrize(
    ("text", "code"), [("$", "EUR"), ("$", None), ("Taler", "XYZ"), ("120.00", "USD")]
)
def test_a_currency_that_cannot_be_is_not_kept(text, code):
    field = currency(text, code)
    assert (field.value, field.status) == (None, UNCERTAIN)
    assert field.note == f"“{text}” could not be matched with a currency."
    assert field.evidence.quote == text


# --- Dates -------------------------------------------------------------------------


def day(text: str, iso: date | None = None, *lines: str, order: Order | None = None, **extra):
    raw = RawInvoice(invoice_date=read(text, **extra), date_order=order, iso_date=iso)
    return interpret(raw, [page(f"Date {text}", *lines)]).invoice_date


@pytest.mark.parametrize("iso", [date(2026, 5, 3), None])
def test_a_date_with_one_reading_is_a_plain_fact(iso):
    field = day("3 May 2026", iso)
    assert (field.value, field.status) == (date(2026, 5, 3), FOUND)
    assert (field.confidence, field.note) == (1, None)


def test_a_date_with_two_readings_is_flagged_with_both():
    field = day("03/04/2026")
    assert (field.value, field.status) == (date(2026, 4, 3), UNCERTAIN)
    assert field.note == "Could be 3 April 2026 or 4 March 2026."


def test_another_date_in_the_document_settles_the_order():
    for order in (None, "dmy", "mdy"):
        field = day("03/04/2026", None, "Due 25/04/2026", order=order)
        assert (field.value, field.status, field.note) == (date(2026, 4, 3), FOUND, None)


@pytest.mark.parametrize(
    ("order", "value", "read_as"),
    [("dmy", date(2026, 4, 3), "3 April 2026"), ("mdy", date(2026, 3, 4), "4 March 2026")],
)
@pytest.mark.parametrize("iso", [date(2026, 4, 3), date(2026, 3, 4), None])
def test_the_model_may_know_the_order_from_the_rest_of_the_document(order, value, read_as, iso):
    """Its own conversion doesn't count: models know that the month comes first, and still write
    the date as if the day did."""
    field = day("03/04/2026", iso, order=order)
    assert (field.value, field.status, field.confidence) == (value, FOUND, INFERRED)
    assert field.note == f"“03/04/2026” was read as {read_as}."


def test_a_conversion_without_the_order_settles_nothing():
    field = day("03/04/2026", date(2026, 3, 4))
    assert (field.value, field.status) == (date(2026, 3, 4), UNCERTAIN)
    assert field.note == "Could be 4 March 2026 or 3 April 2026."


@pytest.mark.parametrize(
    ("text", "iso", "note"),
    [
        ("5 May 2026", date(2026, 6, 5), "Could be 5 June 2026 or 5 May 2026."),
        ("03/04/2026", date(2026, 4, 30), "Could be 30 April 2026 or 3 April 2026."),
    ],
)
def test_a_date_that_contradicts_the_print_is_left_to_a_person(text, iso, note):
    field = day(text, iso)
    assert (field.value, field.status, field.note) == (iso, UNCERTAIN, note)


def test_a_date_in_another_language_is_as_good_as_its_numbers():
    field = day("12 dhjetor 2026", date(2026, 12, 12))
    assert (field.value, field.status, field.confidence) == (date(2026, 12, 12), FOUND, INFERRED)
    assert field.note == "“12 dhjetor 2026” was read as 12 December 2026."
    field = day("mbledhja e tretë 2026", date(2026, 5, 3))
    assert (field.value, field.status) == (date(2026, 5, 3), UNCERTAIN)
    assert field.note == "“mbledhja e tretë 2026” was read as 3 May 2026. Please check it."


def test_what_is_no_date_at_all_is_none():
    """Models fill the gap with whatever stands beside it."""
    for text in ("INV-77", "HDX6TMC", "n/a"):
        assert day(text).status is FieldStatus.MISSING


def test_an_impossible_date_is_invalid():
    field = day("31/02/2026")
    assert (field.value, field.status) == (None, INVALID)
    assert field.evidence.quote == "31/02/2026"


# --- Taxes, charges and discounts ----------------------------------------------------


def test_several_taxes_are_added_up():
    below = RawTax(Reading("9.00", 1, (0.1, 0.3, 0.3, 0.32)))
    field = interpret(RawInvoice(taxes=(taxed("9.00"), below)), [page("x")]).tax
    assert (field.value, field.status) == (Decimal(18), FOUND)
    assert field.evidence.quote == "9.00 + 9.00"
    assert field.evidence.box == (0.1, 0.2, 0.3, 0.32)
    assert field.note == "Sum of 2 tax lines."


def test_every_tax_keeps_its_rate():
    taxes = (taxed("90.00", "9%"), taxed("18.00", "18 %", included=True), taxed("1.00"))
    lines = interpret(RawInvoice(taxes=taxes), [page("x")]).tax_lines
    assert [(line.rate, line.amount, line.included) for line in lines] == [
        (9, 90, False),
        (18, 18, True),
        (None, 1, False),
    ]


@pytest.mark.parametrize("unclear", [{"legibility": 0.7}, {"doubt": "The rate is smudged."}])
def test_a_rate_that_is_hard_to_read_is_left_out(unclear):
    """Or somebody is asked to compare the tax with a rate that isn't on the page."""
    tax = RawTax(read("8.00"), read("6%", **unclear))
    invoice = interpret(RawInvoice(taxes=(tax,)), [scanned()])
    assert [line.rate for line in invoice.tax_lines] == [None]
    assert (invoice.tax.value, invoice.tax.status) == (Decimal(8), FOUND)


def test_a_tax_that_cannot_be_read_spoils_the_sum():
    tax = interpret(RawInvoice(taxes=(taxed("9.00"), taxed("9.0.0"))), [page("x")]).tax
    assert (tax.value, tax.status) == (None, INVALID)
    assert tax.evidence.quote == "9.0.0"


def test_a_sum_with_a_doubtful_part_says_what_is_doubtful():
    doubtful = RawTax(read("9.00", doubt="The second tax is crossed out."))
    tax = interpret(RawInvoice(taxes=(taxed("9.00"), doubtful)), [page("x")]).tax
    assert (tax.value, tax.status) == (Decimal(18), UNCERTAIN)
    assert tax.note == "The second tax is crossed out."


def test_all_other_charges_are_added_up():
    raw = RawInvoice(
        subtotal=read("100.35"),
        charges=(read("40.00"), read("(-)0.35")),
        total=read("140.00"),
    )
    shipping = interpret(raw, [page("x")]).shipping
    assert (shipping.value, shipping.status) == (Decimal("39.65"), FOUND)
    assert shipping.evidence.quote == "40.00 + (-)0.35"
    assert shipping.note == "Sum of 2 charges."


def test_a_discount_is_stored_as_a_positive_amount():
    assert interpret(RawInvoice(discount=read("-£5.00")), [page("x")]).discount.value == Decimal(5)


# --- Line items --------------------------------------------------------------------


def test_line_items_are_typed():
    line = RawLine(
        description=read("Blue widget"),
        quantity=read("2,00"),
        unit_price=read("22,49"),
        tax_rate=(read("10%"),),
        amount=read("44,98"),
    )
    [item] = interpret(RawInvoice(lines=[line]), [page("22,49 44,98")]).line_items
    assert item.description == "Blue widget"
    assert (item.quantity, item.unit_price) == (Decimal("2.00"), Decimal("22.49"))
    assert (item.tax_rate, item.amount) == (Decimal(10), Decimal("44.98"))
    assert item.evidence.quote == "Blue widget 2,00 22,49 10% 44,98"
    assert (item.status, item.note) == ({}, None)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("3 pcs", "3"),
        ("2x", "2"),
        ("x4", "4"),
        ("1.5 hrs", "1.5"),
        ("10 m2", "10"),
        ("2,5 m³", "2.5"),
        ("2 man days", "2"),
        ("1 set(s)", "1"),
        ("12 Std.", "12"),
        ("1 200 kg", "1200"),
        ("3-", "-3"),
        ("-2 pcs", "-2"),
        ("5 個", "5"),
    ],
)
def test_quantities_may_carry_a_unit(text, value):
    assert only_line(quantity=read(text)).quantity == Decimal(value)


@pytest.mark.parametrize("text", ["2 x 6", "1-3", "10 of 12", "5 %", "ten"])
def test_a_quantity_that_is_no_single_number_is_not_readable(text):
    item = only_line(quantity=read(text))
    assert (item.quantity, item.status) == (None, {"quantity": INVALID})


@pytest.mark.parametrize(
    ("text", "value"), [("20 %", "20"), ("7.000%", "7"), ("19,000 %", "19"), ("5.5", "5.5")]
)
def test_a_tax_rate_never_has_thousands(text, value):
    assert only_line(tax_rate=(read(text),)).tax_rate == Decimal(value)


@pytest.mark.parametrize("text", ["2096", "120 %", "-5 %"])
def test_a_tax_rate_that_cannot_be_is_not_readable(text):
    item = only_line(tax_rate=(read(text),))
    assert item.tax_rate is None
    assert item.status == {"tax_rate": INVALID}


@pytest.mark.parametrize(
    ("texts", "rates"), [(("0.20", "0.05"), (20, 5)), (("20", "0.50"), (20, Decimal("0.5")))]
)
def test_a_percentage_is_stored_as_a_fraction_by_excel(texts, rates):
    cells = [read(text, cell=f"D{row}") for row, text in enumerate(texts)]
    lines = [RawLine(tax_rate=(cell,), discount_rate=cell) for cell in cells]
    raw = RawInvoice(lines=lines, taxes=tuple(RawTax(read("5"), cell) for cell in cells[:1]))
    invoice = interpret(raw, [page("x", source=PageSource.SHEET)])
    assert tuple(item.tax_rate for item in invoice.line_items) == rates
    assert tuple(item.discount_rate for item in invoice.line_items) == rates
    assert invoice.tax_lines[0].rate == 20


def test_a_printed_percentage_is_what_it_says():
    item = only_line(tax_rate=(read("0.20"),), discount_rate=read("0.50"))
    assert (item.tax_rate, item.discount_rate) == (Decimal("0.2"), Decimal("0.5"))
    item = only_line(PageSource.SHEET, tax_rate=(read("0.5%", cell="D2"),))
    assert item.tax_rate == Decimal("0.5")


@pytest.mark.parametrize(
    ("printed", "discount", "rate"),
    [
        ({"discount": "10%"}, None, "10"),
        ({"discount": "-12,5 %"}, None, "12.5"),
        ({"discount": "10,00"}, "10.00", None),
        ({"discount": "10,00-"}, "10.00", None),
        ({"discount": "(10,00)"}, "10.00", None),
        ({"discount_rate": "10,00"}, None, "10.00"),
        ({"discount_rate": "10"}, None, "10"),
        ({"discount_rate": "-10 %"}, None, "10"),
    ],
)
def test_the_discount_of_a_line_is_an_amount_or_a_percentage(printed, discount, rate):
    item = only_line(**{name: read(text) for name, text in printed.items()})
    assert item.discount == (discount and Decimal(discount))
    assert item.discount_rate == (rate and Decimal(rate))
    assert item.status == {}


def test_an_unreadable_discount_is_shown_to_a_person():
    item = only_line(discount=read("1O%"))
    assert (item.discount, item.discount_rate) == (None, None)
    assert item.status == {"discount_rate": INVALID}


def test_the_taxes_of_a_line_are_added_up():
    item = only_line(
        tax_rate=(read("9%"), read("9%")), tax=(read("4.50"), read("4.50")), amount=read("59.00")
    )
    assert (item.tax_rate, item.tax, item.amount) == (Decimal(18), Decimal(9), Decimal(59))
    assert item.evidence.quote == "9% 9% 4.50 4.50 59.00"


# --- What is in doubt ----------------------------------------------------------------


def _status(invoice, name):
    return getattr(getattr(invoice, name, None), "status", None)


def test_what_the_model_doubts_goes_to_a_person_with_its_reason():
    reason = "Two dates are stamped on it."
    raw = RawInvoice(
        invoice_number=read("INV-7", doubt=reason),
        invoice_date=read("3 May 2026", doubt=reason),
        currency=read("€", doubt=reason),
        currency_code="EUR",
        total=read("9.50", doubt=reason),
    )
    invoice = interpret(raw, [page("x")])
    for name in ("invoice_number", "invoice_date", "currency", "total"):
        field = getattr(invoice, name)
        assert field.value is not None
        assert (field.status, field.confidence, field.note) == (UNCERTAIN, UNCLEAR, reason)


def test_sums_that_fit_do_not_settle_what_the_model_doubts():
    """It may have made the amount fit, in place of the mistake that is printed."""
    raw = RawInvoice(
        subtotal=read("85.68"),
        taxes=(taxed("7.07"),),
        total=read("92.75", doubt="92.57 is printed."),
        lines=[RawLine(amount=read("85.68", doubt="Written by hand."))],
    )
    invoice = interpret(raw, [page("x")])
    assert (invoice.total.status, invoice.total.note) == (UNCERTAIN, "92.57 is printed.")
    [item] = invoice.line_items
    assert (item.status, item.note) == ({"amount": UNCERTAIN}, "Written by hand.")


def test_a_doubt_about_a_line_concerns_all_of_it():
    line = RawLine(
        description=read("Desk"),
        quantity=read("1"),
        unit_price=read("9.00"),
        amount=read("9.00"),
        doubt="It is crossed out.",
    )
    [item] = interpret(RawInvoice(lines=[line]), [page("x")]).line_items
    assert item.status == dict.fromkeys(
        ("description", "quantity", "unit_price", "amount"), UNCERTAIN
    )
    assert item.note == "It is crossed out."


@pytest.mark.parametrize(
    ("rejected", "note"),
    [
        (
            {"unit_price": "4.50"},
            "“4.50” was suggested as the unit price, but it is not printed there.",
        ),
        (
            {"description": "Widget " * 30, "quantity": "2", "amount": "9.00"},
            f"“{'Widget ' * 8}Wid…”, “2” and “9.00” were suggested, but they are not printed "
            "there.",
        ),
    ],
)
def test_what_is_not_printed_in_a_line_is_left_empty_and_told(rejected, note):
    item = only_line(tax=(read("1.80"),), rejected=rejected)
    assert item.status == dict.fromkeys(rejected, REJECTED)
    assert [getattr(item, column) for column in rejected] == [None] * len(rejected)
    assert (item.tax, item.note) == (Decimal("1.80"), note)


def test_a_line_of_which_nothing_is_printed_keeps_its_place():
    raw = RawInvoice(lines=[RawLine(rejected={"amount": "9.00"}), RawLine(amount=read("5.00"))])
    first, second = interpret(raw, [page("x")]).line_items
    assert (first.amount, first.evidence, first.status) == (None, None, {"amount": REJECTED})
    assert second.amount == Decimal("5.00")


def test_a_tax_of_which_only_a_part_is_printed_is_in_doubt():
    item = only_line(tax=(read("1.80"),), rejected={"tax": "0.90"})
    assert (item.tax, item.status) == (Decimal("1.80"), {"tax": UNCERTAIN})
    assert item.note == "“0.90” was suggested as the tax, but it is not printed there."


def test_the_doubt_of_the_model_is_told_with_what_was_withheld():
    item = only_line(amount=read("9.00"), doubt="It is crossed out.", rejected={"quantity": "2"})
    assert item.status == {"amount": UNCERTAIN, "quantity": REJECTED}
    assert item.note == (
        "It is crossed out. “2” was suggested as the quantity, but it is not printed there."
    )


def test_what_was_hard_to_read_is_uncertain():
    raw = RawInvoice(
        supplier_name=read("Bumphrey-Bond Inc", legibility=0.8),
        customer_name=read("Acme Ltd", legibility=0.95),
        invoice_date=read("3 May 2026", legibility=0.85),
        total=read("$300.02", legibility=0.79),
    )
    invoice = interpret(raw, [scanned()])
    unclear = {name for name in RawInvoice.__annotations__ if _status(invoice, name) == "uncertain"}
    assert unclear == {"supplier_name", "invoice_date", "total"}
    assert (invoice.supplier_name.value, invoice.supplier_name.note) == ("Bumphrey-Bond Inc", None)
    assert invoice.supplier_name.confidence <= UNCLEAR
    assert _status(interpret(raw, [scanned(0.95)]), "customer_name") == "uncertain"


def test_faint_amounts_that_fit_a_sum_are_certain():
    raw = RawInvoice(
        subtotal=read("$85.68", legibility=0.8, confidence=0.8),
        taxes=(RawTax(read("$7.07", legibility=0.8)),),
        total=read("$92.75", legibility=0.99),
    )
    invoice = interpret(raw, [scanned()])
    assert {invoice.subtotal.status, invoice.tax.status, invoice.total.status} == {FOUND}
    assert invoice.subtotal.confidence == 0.8

    raw.total = read("$92.76", legibility=0.99)
    invoice = interpret(raw, [scanned()])
    assert (invoice.subtotal.status, invoice.tax.status) == (UNCERTAIN, UNCERTAIN)
    assert (invoice.total.status, invoice.tax.confidence) == (FOUND, UNCLEAR)


def test_the_unclear_values_of_a_line_are_named():
    hosting = RawLine(
        description=read("Cloud bosting", legibility=0.7),
        quantity=read("1", legibility=0.8),
        unit_price=read("283.79"),
        amount=read("283.79", legibility=0.8),
    )
    setup = RawLine(description=read("Setup"), amount=read("50.00", legibility=0.8))
    lines = interpret(RawInvoice(lines=[hosting, setup]), [scanned()]).line_items
    assert [(line.status, line.note) for line in lines] == [
        ({"description": UNCERTAIN}, None),
        ({"amount": UNCERTAIN}, None),
    ]
