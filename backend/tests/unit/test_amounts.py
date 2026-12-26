from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from docintel.domain.amounts import (
    apart,
    decimal_mark,
    parse_amount,
    parse_with_one_mark,
    sign_around,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1234.56", "1234.56"),
        ("$1,234.56", "1234.56"),
        ("1.234,56 €", "1234.56"),
        ("1 234,56", "1234.56"),
        ("1\u202f234,56\u00a0€", "1234.56"),
        ("CHF 1'234.50", "1234.50"),
        ("₹1,23,456.78", "123456.78"),
        ("USD 99", "99"),
        ("0,99", "0.99"),
        (".50", "0.50"),
        ("1,234,567", "1234567"),
        ("1.234.567", "1234567"),
        ("@11000", "11000"),
        ("R 2 124,87", "2124.87"),
        ("R12,417.24", "12417.24"),
        ("-R 97,25", "-97.25"),
        ("R (97.25)", "-97.25"),
        ("Rs. 1,234/-", "1234"),
        ("1,234.50/-", "1234.50"),
        ("1,234/=", "1234"),
        ("12.50*", "12.50"),
        ("***1.234,56***", "1234.56"),
        ("*1 234", "1234"),
        ("5*", None),
    ],
)
def test_reads_amounts_in_common_formats(text, expected):
    assert parse_amount(text) == (expected and Decimal(expected))


@pytest.mark.parametrize(
    "text",
    [
        "(1,234.56)",
        "-1,234.56",
        "1,234.56-",
        "-$1,234.56",
        "$-1,234.56",
        "1,234.56 CR",
        "(-)1,234.56",
        "(-) ₹1,234.56",
        "₹ (-)1,234.56",
        "(-1,234.56)",
        "$ (1,234.56)",
        "$(1,234.56)",
        "(1,234.56) USD",
        "( $ 1,234.56 )",
        "1,234.56 USD-",
        "1,234.56 USD CR",
        "$1,234.56 cr.",
    ],
)
def test_reads_every_notation_for_negative_amounts(text):
    assert parse_amount(text) == Decimal("-1234.56")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12 700 Ft", "12700"),
        ("120,00 TL", "120.00"),
        ("11,000円", "11000"),
        ("500元", "500"),
        ("45,000원", "45000"),
        ("100.000 đ", "100000"),
        ("99,50 lei", "99.50"),
        ("1 200,50 руб.", "1200.50"),
        ("120,00 лв.", "120.00"),
        ("S/ 1,200.50", "1200.50"),
        ("S/.80.00", "80.00"),
        ("KSh 1,500.00", "1500.00"),
        ("MX$1,234.50", "1234.50"),
        ("US $ 100.00", "100.00"),
        ("RD$ 2,000.00", "2000.00"),
        ("SFr. 120.50", "120.50"),
        ("Q100.00", "100.00"),
        ("RMB 99.00", "99.00"),
        ("NIS 99.90", "99.90"),
        ("KRW 1", "1"),
        ("RSD 1", "1"),
        ("-KSh 120.00", "-120.00"),
        ("(120,00 TL)", "-120.00"),
        ("12 700- Ft", "-12700"),
    ],
)
def test_knows_the_signs_of_many_currencies(text, expected):
    assert parse_amount(text) == Decimal(expected)


@pytest.mark.parametrize(
    ("before", "after", "sign"),
    [
        ("Discount -R ", "", 3),
        ("Discount -KSh ", "", 5),
        ("Discount (Q", ")", (2, 1)),
        ("Discount ", " TL-", 0),
        ("Reference A-R ", "", 0),
    ],
)
def test_the_sign_of_an_amount_may_stand_in_front_of_its_currency(before, after, sign):
    assert sign_around(before, after) == (sign if isinstance(sign, tuple) else (sign, 0))


@pytest.mark.parametrize("text", ["+12.50", "(+)12.50", "+ £12.50", "£+12.50"])
def test_a_plus_may_be_printed_as_well(text):
    assert parse_amount(text) == Decimal("12.50")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1.200,-", "1200"),
        ("1.200,- €", "1200"),
        ("€ 1.200,--", "1200"),
        ("CHF 120.—", "120"),
        ("Fr. 120.-", "120"),
        ("-1.200,-", "-1200"),
        ("1.200,50-", "-1200.50"),
        ("1.200-", "-1200"),
    ],
)
def test_a_dash_in_place_of_the_cents_is_no_minus_sign(text, expected):
    assert parse_amount(text) == Decimal(expected)


def test_francs_are_not_the_french_in_front_of_a_tax_number():
    assert parse_amount("FR40303265045") is None
    assert parse_amount("Fr. 120.50") == parse_amount("120.50 Fr") == Decimal("120.50")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "N/A",
        "INV-1001",
        "12O.50",
        "10%",
        "12/05/2024",
        "1.2.3",
        "1,23.45.6",
        "-",
        "R32",
        "R 16",
        "Q 4",
        "Q3",
        "TL4711",
        "Total 120.00",
        "3 items",
    ],
)
def test_returns_nothing_when_the_text_is_not_an_amount(text):
    assert parse_amount(text) is None


@pytest.mark.parametrize(
    "text", ["99999999999999999999", "123,456,789,012,345,678.90", "0" * 9 + "9" * 15]
)
def test_a_long_run_of_digits_is_a_reference_and_not_an_amount(text):
    assert parse_amount(text) is None


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("$10.526.70", "10526.70"),
        ("1,579,01 €", "1579.01"),
        ("-12.345.678.90", "-12345678.90"),
        ("(1.234.56)", "-1234.56"),
    ],
)
def test_with_one_mark_for_everything_the_groups_tell_the_cents_from_the_thousands(text, value):
    assert parse_with_one_mark(text) == Decimal(value)
    assert parse_amount(text) is None


@pytest.mark.parametrize(
    "text",
    [
        *("12.50", "1.250", "1.250.000", "1,250.00", "12.05.24", "1.2.34", "1234.567.89"),
        *("1.250.0", "1.250.000,00", "Total", "", "123.456.789.012.345.67"),
    ],
)
def test_nothing_else_is_taken_for_an_amount_with_one_mark(text):
    assert parse_with_one_mark(text) is None


def test_three_digits_after_a_single_separator_are_thousands_when_nothing_says_otherwise():
    assert parse_amount("60.000") == Decimal("60000")
    assert parse_amount("28,000") == Decimal("28000")


def test_a_known_decimal_mark_settles_the_ambiguous_case():
    assert parse_amount("1.234", mark=".") == Decimal("1.234")
    assert parse_amount("1.234", mark=",") == Decimal("1234")
    assert parse_amount("1,234", mark=".") == Decimal("1234")


def test_a_leading_zero_can_only_be_a_decimal():
    assert parse_amount("0.125") == Decimal("0.125")


@pytest.mark.parametrize(
    ("texts", "expected"),
    [
        (["2,00", "444,60", "$ 889,20"], ","),
        (["1,234.56", "12.50"], "."),
        (["60.000", "28,000"], None),
        (["1.234.567", "60.000"], ","),
        (["12.50", "9.99", "3,75"], "."),
        ([], None),
    ],
)
def test_learns_the_decimal_mark_from_the_rest_of_the_document(texts, expected):
    assert decimal_mark(texts) == expected


@given(st.decimals(min_value=0, max_value=10_000_000, places=2, allow_nan=False))
def test_any_amount_survives_formatting_in_either_convention(value):
    english = f"{value:,.2f}"
    european = english.translate(str.maketrans(",.", ".,"))
    assert parse_amount(english) == value
    assert parse_amount(european) == value


@pytest.mark.parametrize(
    ("text", "amount", "words"),
    [
        ("Euro 122,00", "122,00", "Euro"),
        ("120.00 Birr", "120.00", "Birr"),
        ("Total: 1.234,50 EUR", "1.234,50", "Total: EUR"),
        ("12 700,50 Birr", "12 700,50", "Birr"),
        ("120.00 (incl. VAT)", "120.00", "(incl. VAT)"),
        ("1.200,- Birr", "1.200,-", "Birr"),
        ("Birr -120.00", "-120.00", "Birr"),
        ("Birr (120.00)", "-120.00", "Birr"),
        ("120.00- Birr", "-120.00", "Birr"),
        ("Pre-paid 120.00", "120.00", "Pre-paid"),
        ("$1,234.56", "$1,234.56", ""),
        ("see note 3", "3", "see note"),
    ],
)
def test_an_amount_is_told_apart_from_the_words_around_it(text, amount, words):
    assert apart(text) == (amount, words)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Birr",
        "2 x 50.00 Birr",
        "12O.50",
        "10 % Birr",
        "INV-1001",
        "-Birr 120.00",
        "120.00 Birr-",
        "120.00 Birr CR",
        "(Birr 120.00",
        "120.00) Birr",
        "2026-05-12",
        "< 120.00 Birr",
    ],
)
def test_nothing_is_taken_apart_if_the_number_or_its_sign_is_not_clear(text):
    assert apart(text) == (text, "")
