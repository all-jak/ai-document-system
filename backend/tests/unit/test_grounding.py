"""A value counts only if it is printed where the model says it is, or at least nearby."""

from dataclasses import replace

import pytest

from docintel.extraction.grounding import Grounder
from docintel.pipeline.layout import PageSource

from .drawing import draw

INVOICE = """
    Acme Trading Ltd                    Invoice INV-10442
    1 Main Street                       12 May 2026
    Bill to: Northwind Wholesale and
    Distribution GmbH
    Widget           2       4.50       9.00
    Total                           $1,234.50
"""


@pytest.fixture
def grounder():
    return Grounder([draw(INVOICE)])


def test_lines_are_numbered_across_pages():
    grounder = Grounder([draw("First\nSecond", number=3), draw("Third", number=4)])
    assert grounder.listing == (
        '<page number="3">\n1: First\n2: Second\n</page>\n<page number="4">\n3: Third\n</page>'
    )


def test_a_printed_value_comes_back_with_its_position(grounder):
    found = grounder.find("INV-10442", line=1)
    assert found.text == "INV-10442"
    assert found.page == 1
    assert found.box[0] == pytest.approx(0.44, abs=0.01)
    assert found.confidence == 1


def test_the_text_is_kept_as_printed(grounder):
    assert grounder.find("ACME  TRADING LTD", line=1).text == "Acme Trading Ltd"


def test_a_value_on_another_line_is_found_with_less_confidence(grounder):
    found = grounder.find("12 May 2026", line=6)
    assert found.text == "12 May 2026"
    assert 0.6 <= found.confidence < 1


def test_a_value_that_is_not_printed_is_not_found(grounder):
    assert grounder.find("INV-99999", line=1) is None
    assert grounder.find("", line=1) is None
    assert grounder.find("INV-10442", line=999).text == "INV-10442"


@pytest.mark.parametrize("part", ["234.50", "1,234", "1,234.5", "34.50", "234"])
def test_part_of_a_number_is_not_the_number(grounder, part):
    assert grounder.find(part, line=6) is None


@pytest.mark.parametrize("part", ["10442", "INV-104", "INV", "Trad"])
def test_part_of_an_identifier_or_word_is_not_a_value(grounder, part):
    assert grounder.find(part, line=1, whole=True) is None


@pytest.mark.parametrize(
    ("printed", "name"),
    [
        ("請求先株式会社アクメ商事御中", "株式会社アクメ商事"),
        ("株式会社アクメ商事TEL03-1234-5678", "株式会社アクメ商事"),
        ("发票抬头北京某某科技有限公司税号91110108", "北京某某科技有限公司"),
        ("ผู้ขายบริษัทตัวอย่างจำกัดเลขที่ผู้เสียภาษี", "บริษัทตัวอย่างจำกัด"),
        ("供应商Acme Ltd地址", "Acme Ltd"),
    ],
)
def test_a_name_needs_no_space_around_it_where_none_is_written(printed, name):
    assert Grounder([draw(printed)]).find(name, line=1).text == name


@pytest.mark.parametrize(
    ("printed", "number"),
    [
        ("請求書番号INV-001号", "INV-001"),
        ("第2024-001号", "2024-001"),
        ("เลขที่IV67/001", "IV67/001"),
    ],
)
def test_nor_does_a_number_among_such_words(printed, number):
    grounder = Grounder([draw(printed)])
    assert grounder.find(number, line=1, whole=True).text == number


@pytest.mark.parametrize("part", ["001", "2024-001", "2024"])
def test_part_of_a_number_that_begins_with_such_a_word_is_not_the_number(part):
    assert Grounder([draw("番号 請-2024-0011")]).find(part, line=1, whole=True) is None


def test_currency_and_units_may_touch_a_number(grounder):
    assert grounder.find("1,234.50", line=6).text == "1,234.50"
    assert grounder.find("$1,234.50", line=6).text == "$1,234.50"
    page = Grounder([draw("Bolts    x25    0.42    10.50")])
    assert page.find("25", line=1).text == "25"


@pytest.mark.parametrize(
    "printed",
    [
        "(120.00)",
        "(£120.00)",
        "-120.00",
        "£-120.00",
        "-£120.00",
        "−120.00",
        "- 120.00",
        "- £ 120.00",
        "120.00-",
        "120.00 CR",
        "120.00CR",
        "(-)120.00",
        "(-) £120.00",
    ],
)
def test_the_sign_of_an_amount_is_never_left_out(printed):
    grounder = Grounder([draw(f"Total          {printed}")])
    assert grounder.find("120.00", line=1, amount=True).text == printed


@pytest.mark.parametrize(
    "printed",
    [
        "Total 120.00",
        "Office chair - 120.00",
        "Total (incl. VAT) 120.00",
        "Total (GBP 120.00 incl. VAT)",
        "Rounded 120.00,-",
        "Total 120.00   -",
        "INV-7 120.00 credited",
        "Total £120.00",
    ],
)
def test_what_is_no_sign_does_not_join_an_amount(printed):
    assert Grounder([draw(printed)]).find("120.00", line=1, amount=True).text == "120.00"


def test_only_amounts_are_looked_at_for_a_sign():
    assert Grounder([draw("Office chair (black)")]).find("black", line=1).text == "black"


def test_a_name_may_run_over_two_lines(grounder):
    found = grounder.find("Northwind Wholesale and Distribution GmbH", line=3)
    assert found.text == "Northwind Wholesale and Distribution GmbH"
    assert found.box[1] < 0.07 < found.box[3]


def test_different_dashes_and_quotes_are_the_same_character():
    page = Grounder([draw("Müller’s Bäckerei – Köln")])
    assert page.find("Müller's Bäckerei - Köln", line=1).text == "Müller’s Bäckerei – Köln"


def test_spaces_lost_by_ocr_are_put_back():
    """The model has seen the picture."""
    page = Grounder([draw("AcmeTrading Ltd     Steelbolts, M 8", source=PageSource.OCR)])
    assert page.find("Acme Trading  Ltd", line=1).text == "Acme Trading Ltd"
    assert page.find("Steel bolts, M8", line=1).text == "Steel bolts, M8"


def test_in_every_other_way_the_text_stays_as_it_is_printed():
    scan = Grounder([draw("ACMETrading Ltd     -120.00", source=PageSource.OCR)])
    assert scan.find("Acme Trading Ltd", line=1).text == "ACMETrading Ltd"
    assert scan.find("120.00", line=1, amount=True).text == "-120.00"
    digital = Grounder([draw("AcmeTrading Ltd")])
    assert digital.find("Acme Trading Ltd", line=1).text == "AcmeTrading Ltd"


def test_a_line_that_was_read_on_a_picture_is_treated_like_one_of_a_scan():
    """Such as the name on the logo of a page that is digital otherwise."""
    page = draw("AcmeTrading Ltd\nBolts 0ne box of ten")
    logo = {word for word in page.words if word.y0 < 0.04}
    page.words = [replace(word, confidence=0.95) if word in logo else word for word in page.words]
    grounder = Grounder([page])
    assert grounder.find("Acme Trading Ltd", line=1).text == "Acme Trading Ltd"
    assert grounder.find("Acme Tradlng Ltd", line=1).doubt
    assert grounder.find("Bolts one box of ten", line=2) is None


def test_a_misread_character_on_a_scan_is_accepted_with_a_warning():
    page = Grounder([draw("Acme Tradlng Ltd        1.8l8,00", source=PageSource.OCR)])
    name = page.find("Acme Trading Ltd", line=1)
    assert name.text == "Acme Trading Ltd"
    assert name.confidence <= 0.5
    assert page.find("1.818,00", line=1).confidence <= 0.5
    assert page.find("Globex Corporation", line=1) is None


BLURRED = "Bolts      12.000     45.90     -$10.526.70"


@pytest.mark.parametrize(
    ("said", "text"),
    [("12,000", "12,000"), ("45,90", "45,90"), ("$10,526.70", "-$10,526.70")],
)
def test_a_number_may_have_other_marks_where_ocr_read_it(said, text):
    """In a blurred picture it takes commas for dots, but the model has seen the picture."""
    printed = Grounder([draw(BLURRED, source=PageSource.OCR)])
    found = printed.find(said, line=1, amount=True)
    assert (found.text, found.doubt) == (text, None)
    assert found.box == printed.find(text.replace(",", "."), line=1).box
    assert max(found.confidence, found.legibility) <= 0.5  # until a sum proves it


@pytest.mark.parametrize("said", ["45,80", "4,590", "1,2000", "0,00"])
def test_every_digit_of_such_a_number_has_to_be_the_same(said):
    printed = Grounder([draw(BLURRED, source=PageSource.OCR)])
    assert printed.find(said, line=1, numeric=True) is None


def test_commas_are_no_dots_in_other_texts_and_on_digital_pages():
    assert Grounder([draw(BLURRED, source=PageSource.OCR)]).find("45,90", line=1) is None
    assert Grounder([draw(BLURRED)]).find("45,90", line=1, numeric=True) is None


def test_the_printed_marks_stay_if_there_are_more_than_were_seen():
    printed = Grounder([draw("Refund   -Rs. 1.234.00", source=PageSource.OCR)])
    assert printed.find("1,234.00", line=1, amount=True).text == "-Rs. 1.234.00"


def test_a_line_is_known_by_its_numbers_whatever_their_marks_are():
    texts = ["45,90", "$10,526.70", "9,00"]
    assert Grounder([draw(BLURRED, source=PageSource.OCR)]).count(texts, line=1) == 2
    assert Grounder([draw(BLURRED)]).count(texts, line=1) == 0


def test_near_misses_are_refused_in_digital_documents():
    page = Grounder([draw("Acme Tradlng Ltd        1.828,00")])
    assert page.find("Acme Trading Ltd", line=1) is None
    assert page.find("1.818,00", line=1) is None


def test_a_label_may_touch_the_number_it_introduces():
    page = Grounder([draw("Invoice No.4711")])
    assert page.find("4711", line=1, whole=True).text == "4711"


def test_the_search_can_be_kept_to_some_of_the_lines():
    page = Grounder([draw("Widget\n4.50\nother\n9.00")])
    assert page.around(1, by=1) == [1, 2]
    assert page.around(3) == [3, 2, 4, 1]
    assert page.find("4.50", line=1, among=[1, 2]).text == "4.50"
    assert page.find("9.00", line=1, among=[1, 2]) is None


def test_the_lines_are_searched_in_the_given_order():
    page = Grounder([draw("1 x 9.00\n2 x 9.00\n3 x 9.00")])
    heights = [page.find(f"{number} x", line=number).box[1] for number in (1, 2, 3)]
    assert page.find("9.00", line=3, among=[3, 1, 2]).box[1] == heights[2]
    assert page.find("9.00", line=3, among=[1, 3]).box[1] == heights[0]


BESIDE_OTHERS = """
    Bill to: Northwind Wholesale and      Invoice date     12 May 2026
    Distribution GmbH, Berlin             Due date         11 June 2026
    Order no.     PO-2026-                Premium copy paper      2     4.50     9.00
                  00417                   A4, 80 g/m²
                                          bright white
"""


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("Northwind Wholesale and Distribution GmbH", 1),
        ("PO-2026-00417", 3),
        ("Premium copy paper A4, 80 g/m² bright white", 3),
        ("Premium copy paper A4, 80 g/m²", 4),
    ],
)
def test_a_text_goes_on_below_with_other_columns_beside_it(text, line):
    found = Grounder([draw(BESIDE_OTHERS)]).find(text, line)
    assert found.text == text
    assert found.box[1] < found.box[3] - 0.02


@pytest.mark.parametrize(
    "text",
    [
        "Northwind Wholesale and Due date",
        "Northwind Wholesale Distribution GmbH",
        "Wholesale and Distribution",
        "Premium copy paper bright white A4",
    ],
)
def test_only_what_follows_directly_below_belongs_together(text):
    found = Grounder([draw(BESIDE_OTHERS)]).find(text, 1)
    assert found is None or found.text == "Wholesale and Distribution"


def test_what_was_misread_is_shown_beside_what_it_is_taken_for():
    page = Grounder([draw("Total        1.8l8,00", source=PageSource.OCR)])
    assert page.find("1.818,00", line=1).doubt == "Unclear print: “1.8l8,00”."
    assert Grounder([draw("Total  9.00")]).find("9.00", line=1).doubt is None


def test_what_only_the_picture_shows_is_kept_and_doubted():
    scan = Grounder([draw("Total\nThank you", source=PageSource.OCR)])
    seen = scan.seen("€ 27.80", line=1)
    assert (seen.text, seen.page, seen.confidence) == ("€ 27.80", 1, 0.5)
    assert seen.box == scan.find("Total", line=1).box
    assert "picture" in seen.doubt
    assert scan.seen("€ 27.80", line=3) is None
    assert Grounder([draw("Total")]).seen("€ 27.80", line=1) is None
