from dataclasses import replace

import pytest

from docintel.pipeline.layout import Page, PageSource, Word, cover


def page(*words):
    return Page(
        number=1,
        width=1000,
        height=1000,
        source=PageSource.TEXT,
        words=[Word(text, x0, y0, x0 + 0.01 * len(text), y0 + 0.02) for text, x0, y0 in words],
    )


def test_words_on_one_line_form_a_row_even_when_slightly_uneven():
    rows = page(("Total", 0.1, 0.500), ("110.00", 0.8, 0.504), ("Next", 0.1, 0.53)).rows()
    assert [[segment.text for segment in row.segments] for row in rows] == [
        ["Total", "110.00"],
        ["Next"],
    ]


def test_a_wide_gap_separates_segments_and_a_space_does_not():
    rows = page(("Invoice", 0.1, 0.1), ("number", 0.18, 0.1), ("INV-1", 0.5, 0.1)).rows()
    assert [segment.text for segment in rows[0].segments] == ["Invoice number", "INV-1"]


@pytest.mark.parametrize("sign", ["-£", "−$", "(-)USD", "£-"])
def test_a_minus_with_its_currency_belongs_to_the_number_far_to_the_right(sign):
    """Accounting formats of spreadsheets print them at the left edge of the cell."""
    row = page(("Discount", 0.1, 0.1), (sign, 0.6, 0.1), ("50.00", 0.8, 0.1)).rows()[0]
    assert [segment.text for segment in row.segments] == ["Discount", f"{sign} 50.00"]


@pytest.mark.parametrize(
    ("first", "second"), [("£", "50.00"), ("-", "50.00"), ("-£", "none"), ("all-", "50.00")]
)
def test_other_words_stay_apart_from_a_number_far_to_the_right(first, second):
    row = page((first, 0.6, 0.1), (second, 0.8, 0.1)).rows()[0]
    assert [segment.text for segment in row.segments] == [first, second]


def test_text_reads_top_to_bottom_and_left_to_right():
    text = page(("B", 0.5, 0.1), ("A", 0.1, 0.1), ("C", 0.1, 0.2)).text
    assert text == "A  B\nC"


def test_a_box_covers_all_its_words():
    words = page(("Acme", 0.1, 0.1), ("Ltd", 0.15, 0.1)).words
    assert cover(words) == (0.1, 0.1, 0.18, 0.12)


def sized(*words):
    """Words as (text, x, y, height), with letters half as wide as high."""
    return Page(
        1,
        1000,
        1000,
        PageSource.TEXT,
        [Word(text, x, y, x + 0.5 * h * len(text), y + h) for text, x, y, h in words],
    )


SUMS = [
    (text, x, y, 0.013)
    for y, *texts in ((0.50, "Subtotal", "100.00"), (0.52, "VAT", "20.00"), (0.54, "Total", "120"))
    for text, x in zip(texts, (0.1, 0.8), strict=True)
]


def test_a_watermark_does_not_pull_lines_together():
    rows = sized(*SUMS, ("COPY", 0.12, 0.48, 0.1)).rows()
    assert [[segment.text for segment in row.segments] for row in rows] == [
        ["Subtotal", "100.00"],
        ["VAT", "20.00"],
        ["Total", "120"],
        ["COPY"],
    ]


def test_a_watermark_is_much_larger_than_the_text_even_if_there_is_a_lot_of_small_print():
    small_print = [
        ("terms", 0.1 * column, 0.8 + 0.01 * row, 0.006) for column in range(9) for row in range(9)
    ]
    lines = sized(*SUMS, ("COPY", 0.12, 0.48, 0.1), *small_print).text.split("\n")
    assert lines[:3] == ["Subtotal  100.00", "VAT  20.00", "Total  120"]
    assert lines[3:] == [*["  ".join(["terms"] * 9)] * 9, "COPY"]


def test_a_stamp_beside_a_sum_is_no_part_of_that_line():
    stamp = [("PAID", 0.3, 0.49, 0.036), ("2026", 0.4, 0.49, 0.036)]
    rows = sized(("Total", 0.1, 0.5, 0.013), ("120.00", 0.8, 0.5, 0.013), *stamp).rows()
    assert sorted(row.text for row in rows) == ["PAID 2026", "Total  120.00"]


def test_a_sum_in_large_type_stays_beside_its_label():
    lines = [("Subtotal", 0.1, 0.48, 0.013), ("100", 0.8, 0.48, 0.013), ("Total", 0.1, 0.5, 0.013)]
    rows = sized(*lines, ("120.00", 0.7, 0.488, 0.035), ("Thanks", 0.1, 0.525, 0.013)).rows()
    assert [row.text for row in rows] == ["Subtotal  100", "Total  120.00", "Thanks"]


def test_slanted_words_belong_to_no_line():
    stamp = [
        Word(text, x, 0.4, x + 0.1, 0.52, slanted=True) for text, x in (("PAID", 0.5), ("13", 0.6))
    ]
    plain = sized(*SUMS)
    stamped = replace(plain, words=[*stamp, *plain.words], _rows=None)
    assert stamped.text == plain.text + "\nPAID 13"
    assert Page.from_json(stamped.to_json()).text == stamped.text


def test_texts_that_are_slanted_in_different_places_stay_apart():
    margin = [
        Word(text, 0.03, y0, 0.045, y1, slanted=True)
        for text, y0, y1 in (("Registered", 0.75, 0.8), ("in", 0.735, 0.745), ("Zamora", 0.7, 0.73))
    ]
    stamp = [
        Word(text, x, 0.4, x + 0.1, 0.52, slanted=True) for text, x in (("PAID", 0.5), ("13", 0.6))
    ]
    plain = sized(*SUMS)
    page = replace(plain, words=[*margin, *stamp, *plain.words], _rows=None)
    assert [row.text for row in page.rows()[-2:]] == ["Registered in Zamora", "PAID 13"]


TITLE = ("INVOICE", 0.1, 0.1, 0.04)
ADDRESS = [("Acme", 0.6, 0.1, 0.013), ("12", 0.6, 0.115, 0.013), ("Oak", 0.62, 0.115, 0.013)]


@pytest.mark.parametrize("value", ["#10442", "10442", "INV-10442", "No. 7"])
def test_a_large_title_belongs_to_the_number_behind_it(value):
    first, *rest = value.split()
    behind = [(first, 0.25, 0.12, 0.013), *((word, 0.28, 0.12, 0.013) for word in rest)]
    texts = [
        segment.text for row in sized(TITLE, *behind, *ADDRESS).rows() for segment in row.segments
    ]
    assert f"INVOICE {value}" in texts


def test_a_large_title_stands_alone_beside_other_text():
    assert sized(TITLE, ("Acme", 0.25, 0.12, 0.013)).text == "INVOICE\nAcme"
    assert sized(TITLE, ("120.00", 0.25, 0.12, 0.013)).text == "INVOICE\n120.00"
    assert sized(TITLE, ("#10442", 0.6, 0.12, 0.013)).text == "INVOICE\n#10442"
    assert sized(TITLE, *ADDRESS).text == "INVOICE\nAcme\n12 Oak"


def test_large_text_is_listed_where_it_begins_not_at_its_middle():
    # The heading of a box on the right must not come in front of the large name on the left:
    # it would read as the heading of that name.
    heading = [("Bill", 0.6, 0.092, 0.01), ("to", 0.625, 0.092, 0.01)]
    below = [("Quay", 0.06, 0.12, 0.01), ("Globex", 0.6, 0.12, 0.01)]
    page = sized(*heading, ("Northwind", 0.06, 0.09, 0.024), *below)
    assert page.text == "Northwind\nBill to\nQuay  Globex"


def scanned(*words, digit=0.36):
    """Words as (text, x). Their boxes are higher than the text, as those of OCR are."""
    boxes = [Word(text, x, 0.1, x + 0.008 * len(text), 0.1 + 0.022) for text, x in words]
    return Page(1, 1000, 1000, PageSource.OCR, boxes, digit=digit)


def test_columns_that_stand_close_together_are_apart_on_a_scan():
    texts = [("Omschrijving", 0.1), ("Totaal", 0.4), ("Btw", 0.4 + 6 * 0.008 + 0.018)]
    [row] = scanned(*texts).rows()
    assert [segment.text for segment in row.segments] == ["Omschrijving", "Totaal", "Btw"]


def test_words_of_a_text_stay_together_on_a_scan():
    end = 0.1 + 9 * 0.008
    [row] = scanned(("Stainless", 0.1), ("steel", end + 0.004), ("hinge", end + 0.056)).rows()
    assert [segment.text for segment in row.segments] == ["Stainless steel hinge"]


def test_wide_letters_have_wide_spaces_on_a_scan():
    texts = [("Totaal", 0.4), ("Btw", 0.4 + 6 * 0.008 + 0.018)]
    assert [segment.text for segment in scanned(*texts).rows()[0].segments] == ["Totaal", "Btw"]
    assert scanned(*texts, digit=0.55).text == "Totaal Btw"


def test_three_zeros_belong_to_the_number_in_front_of_them():
    """A till may print its total in letters of twice the width, "20 000"."""
    [row] = scanned(("TOTAL", 0.1), ("20", 0.4), ("000", 0.435)).rows()
    assert [segment.text for segment in row.segments] == ["TOTAL", "20 000"]
    [row] = scanned(("TOTAL", 0.1), ("20", 0.4), ("000", 0.6)).rows()
    assert [segment.text for segment in row.segments] == ["TOTAL", "20", "000"]


def test_how_wide_letters_are_is_kept_with_the_page():
    page = scanned(("Totaal", 0.4), digit=0.41)
    assert Page.from_json(page.to_json()).digit == 0.41


def test_an_empty_page_has_no_rows():
    assert page().rows() == []
    assert page().text == ""


def scan(certainty, *warnings):
    return Page(1, 1000, 1000, PageSource.OCR, [], ocr_confidence=certainty, warnings=warnings)


def test_a_scan_is_hard_to_read_when_ocr_doubts_many_of_its_words():
    assert scan(0.96).is_hard_to_read
    assert not scan(0.99, "blurry").is_hard_to_read
    assert not scan(0, "blank").is_hard_to_read
    assert not page(("Total", 0.1, 0.5)).is_hard_to_read


def test_a_word_has_to_be_clearer_on_a_page_that_is_hard_to_read():
    assert scan(0.99).is_legible(0.95)
    assert not scan(0.99).is_legible(0.9)
    assert scan(0.96).is_legible(0.99)
    assert not scan(0.96).is_legible(0.95)
    assert page(("Total", 0.1, 0.5)).is_legible(1.0)
