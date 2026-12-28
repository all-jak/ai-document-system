import pytest

from docintel.domain.identity import (
    LONGEST_KEY,
    company_key,
    company_similarity,
    is_cut_short,
    is_in_address,
    is_same_name,
    is_shortened,
    loose_number_key,
    number_key,
)


@pytest.mark.parametrize(
    "text", ["INV-2024/001", "inv 2024 001", "#INV-2024-001", "INV2024001", " INV_2024.001 "]
)
def test_invoice_numbers_that_differ_only_in_punctuation_share_a_key(text):
    assert number_key(text) == "INV2024001"


def test_leading_zeros_are_part_of_the_number():
    assert number_key("0012") != number_key("12")


def test_the_loose_key_absorbs_characters_that_ocr_confuses():
    assert loose_number_key("INV-1O01") == loose_number_key("INV-1001")
    assert loose_number_key("INV-S5B8") == loose_number_key("INV-5588")
    assert loose_number_key("INV-1001") != loose_number_key("INV-1002")


def test_an_empty_number_has_no_key():
    assert number_key(" - ") is None
    assert number_key(None) is None


@pytest.mark.parametrize("make", [number_key, loose_number_key, company_key])
def test_a_key_is_short_enough_for_an_index_of_the_database(make):
    assert len(make("𠮷" * 6000).encode()) == 4 * LONGEST_KEY < 2700
    assert len(make("ﷺ" * 400)) == LONGEST_KEY  # one character that stands for many


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Acme Trading Ltd", "ACME TRADING LIMITED"),
        ("Hopkins and Sons", "Hopkins & Sons"),
        ("Müller GmbH", "Muller G.m.b.H."),
        ("Bradley-Andrade", "Bradley Andrade"),
        ("Faust e.V.", "Faust eV"),
        ("Wohnbau e. G.", "Wohnbau"),
        ("Preiß KGaA", "Preiss"),
        ("Zalando SE", "Zalando"),
        ("Citibank, N.A.", "Citibank"),
        ("Ny A/S", "NY AS"),
        ("Rey S/A", "Rey S.A"),
        ("Olivi S.r.l.", "OLIVI SRL"),
    ],
)
def test_the_same_company_written_differently_is_recognised(left, right):
    assert company_similarity(left, right) >= 0.9


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Acme Trading Ltd", "Acme Trading Ltd"),
        ("Acme Trading Ltd", "ACME TRADING LTD."),
        ("Acme", "Acme Ltd"),
        ("Müller GmbH & Co. KG", "Muller"),
        ("Weber & Söhne GmbH & Co. KG", "Weber & Söhne"),
    ],
)
def test_a_name_is_the_same_with_and_without_its_legal_form(left, right):
    assert is_same_name(left, right)
    assert is_same_name(right, left)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Acme Ltd", "Acme GmbH"),
        ("Weber GmbH", "Weber GmbH & Co. KG"),
        ("Acme", "Acne"),
        ("Acme", None),
        (None, None),
        ("", ""),
    ],
)
def test_another_legal_form_is_another_company(left, right):
    assert not is_same_name(left, right)
    assert not is_same_name(right, left)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Acme Trading Ltd", "Apex Holdings Ltd"),
        ("Smith PLC", "Garcia PLC"),
        ("EV Cars Ltd", "Cars Ltd"),
        ("SE Cars Ltd", "Cars Ltd"),
        ("Acme", None),
    ],
)
def test_different_companies_are_not_confused(left, right):
    assert company_similarity(left, right) < 0.75


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Oakline", "Oakline Office Supplies GmbH & Co. KG"),
        ("Telekom", "Deutsche Telekom AG"),
        ("Acme Trading Ltd", "Acme Paper and Trading"),
    ],
)
def test_a_name_may_lack_words_of_the_other_one(one, other):
    assert is_shortened(one, other)
    assert is_shortened(other, one)


@pytest.mark.parametrize(
    ("one", "other"),
    [("Acme", "Acme Ltd"), ("Acme Paper", "Acme Tools"), ("Acme", None), (None, None), ("", "")],
)
def test_a_name_is_not_shortened_if_no_word_is_missing(one, other):
    assert not is_shortened(one, other)
    assert not is_shortened(other, one)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("12345", "00012345"),
        ("10045", "INV-10045"),
        ("10045", "INV10045"),
        ("815", "RE-2026-0815"),
        ("inv 7", "INV-0007"),
    ],
)
def test_a_number_may_lack_its_beginning(one, other):
    assert is_cut_short(one, other)
    assert is_cut_short(other, one)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("5", "INV-1005"),
        ("815/2026", "2026/0815"),
        ("10045", "10045-A"),
        ("A", "10045-A"),
        ("INV-1001", "INV-1002"),
        ("10045", None),
        (None, None),
        ("", ""),
    ],
)
def test_other_numbers_are_not_cut_short(one, other):
    assert not is_cut_short(one, other)
    assert not is_cut_short(other, one)


@pytest.mark.parametrize(
    ("name", "address", "expected"),
    [
        ("Tropea-Lovato s.r.l.", "tropealovato.example", True),
        ("Acme Trading Ltd", "acme.co.uk", True),
        ("Acme Trading Ltd", "mail.acmetrading.example", True),
        ("Acme Ltd", "acmeparts.example", True),
        ("Cantón e Hijos S.L.", "canton.example", True),
        ("Müller GmbH", "mueller.example", True),
        ("Acme Trading Ltd", "trading.example", False),
        ("The Old Mill Ltd", "the.example", False),
        ("Acme Ltd", "globex.example", False),
        ("", "acme.example", False),
    ],
)
def test_whether_a_web_address_carries_a_company_name(name, address, expected):
    assert is_in_address(name, address) is expected
