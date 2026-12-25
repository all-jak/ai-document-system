from decimal import Decimal

import pytest

from docintel.domain.currency import CURRENCY_CODES, SIGNS, WORDS, mark_in, meanings, minor_unit


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("EUR", {"EUR"}),
        ("eur", {"EUR"}),
        ("(EUR)", {"EUR"}),
        ("US Dollar (USD)", {"USD"}),
        ("USD $", {"USD"}),
        ("€", {"EUR"}),
        ("A$", {"AUD"}),
        ("US$", {"USD"}),
        ("Kč", {"CZK"}),
        ("Rp", {"IDR"}),
        ("£ or $", None),
        ("Euro", {"EUR"}),
        ("EUROS", {"EUR"}),
        ("Taler", set()),
        ("złotych", {"PLN"}),
        ("рублей", {"RUB", "BYN"}),
        ("руб.", {"RUB", "BYN"}),
        ("US $", {"USD"}),
        ("RD$", {"DOP"}),
        ("S/.", {"PEN"}),
        ("TL", {"TRY"}),
        ("KSh", {"KES"}),
        ("円", {"JPY"}),
        ("원", {"KRW"}),
        ("￥", {"JPY", "CNY"}),
        ("Q", {"GTQ"}),
        ("Question", set()),
        ("Total", set()),
        ("120.00", set()),
        ("CADILLAC", set()),
        ("", set()),
    ],
)
def test_what_a_printed_sign_or_code_stands_for(text, codes):
    found = meanings(text)
    assert found == codes if codes is not None else {"GBP", "USD"} <= found


@pytest.mark.parametrize(
    ("sign", "some", "never"),
    [
        ("$", {"USD", "AUD", "CAD", "NZD", "SGD", "MXN"}, "EUR"),
        ("£", {"GBP", "EGP"}, "USD"),
        ("¥", {"JPY", "CNY"}, "USD"),
        ("kr", {"DKK", "NOK", "SEK", "ISK"}, "EUR"),
        ("Rs.", {"INR", "PKR", "LKR"}, "RUB"),
        ("Dollars", {"USD", "AUD", "CAD"}, "EUR"),
        ("Franken", {"CHF"}, "EUR"),
        ("pounds sterling", {"GBP"}, "USD"),
        ("元", {"CNY", "TWD"}, "JPY"),
        ("dinars", {"TND", "KWD", "RSD"}, "EUR"),
    ],
)
def test_some_signs_are_shared_by_several_currencies(sign, some, never):
    assert some <= meanings(sign)
    assert never not in meanings(sign)


@pytest.mark.parametrize("known", [SIGNS, WORDS])
def test_every_meaning_is_a_currency(known):
    for sign, codes in known.items():
        assert codes
        assert set(codes.split()) <= CURRENCY_CODES, sign
        assert meanings(sign) == set(codes.split()), sign


def test_the_smallest_amount_depends_on_the_currency():
    assert (minor_unit("JPY"), minor_unit("KWD"), minor_unit("EUR"), minor_unit(None)) == (
        Decimal(1),
        Decimal("0.001"),
        Decimal("0.01"),
        Decimal("0.01"),
    )


def test_three_digits_behind_a_mark_are_decimals_in_some_currencies():
    assert (mark_in("KWD", None), mark_in("TND", None)) == (".", ",")
    assert mark_in("OMR", ",") == ","  # the other amounts say so
    assert (mark_in("EUR", None), mark_in("EUR", ",")) == (None, ",")
    assert mark_in("IDR", ",") is None  # there are no decimals at all
