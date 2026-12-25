"""Where the words of a line stand on a scan, told by the places of its characters."""

import pytest
from reportlab.pdfbase.pdfmetrics import stringWidth

from docintel.pipeline.scanned import ScannedLine, Typeface, typeface_of, words_in

SIZE = 10
DIGIT = stringWidth("0", "Helvetica", SIZE)
PADDING = 5
"""The box around a line reaches this far beyond its text."""
HEIGHTS = {"Courier": 12}
"""Of the box around a line. It is 16 for other typefaces, whose letters are narrower."""
USUAL = Typeface()
TYPEWRITER = Typeface(contrast=0, digit=0.5)


def printed(*parts, font="Helvetica", seen=None, exact=False, height=None):
    """A line made of texts and of gaps, given in points, as the recogniser tells it, and the
    beginning and end of each text. Unless ``seen`` says otherwise it reads a space in each gap."""
    height = height or HEIGHTS.get(font, 16)
    step = height / 6  # the recogniser sees a line in steps this wide
    texts, places, middles, x = [], [], [], PADDING
    for part in parts:
        if not isinstance(part, str):
            x += part
            continue
        for char in part:
            width = stringWidth(char, font, SIZE)
            if not char.isspace():
                middles.append(x + width / 2)
            x += width
        texts.append(part)
        places.append((x - stringWidth(part, font, SIZE), x))
    length = x + PADDING
    if not exact:
        middles = [(int(middle / step) + 0.5) * step for middle in middles]
    reading = ScannedLine(
        seen or " ".join(texts), 0.99, tuple(middle / length for middle in middles), height / length
    )
    return reading, [(start, end) for start, end in places], length


def check(reading, places, length, tolerance, typeface=USUAL):
    words = words_in(reading, typeface)
    assert len(words) == len(places)
    for word, (start, end) in zip(words, places, strict=True):
        assert word.start * length == pytest.approx(start, abs=tolerance)
        assert word.end * length == pytest.approx(end, abs=tolerance)
    return [word.text for word in words]


@pytest.mark.parametrize(
    "text",
    ["Totaal", "1.250,00", "111.111,11", "Widgets", "Millimetre", "W", "7", "EUR", "INV-0042"],
)
def test_a_word_stands_where_its_characters_are(text):
    """The box of a line is wider than its text."""
    assert check(*printed(text, exact=True), DIGIT / 3) == [text]
    assert check(*printed(text), DIGIT) == [text]


def test_a_wide_gap_between_two_words_is_kept():
    """Two columns that stand close together are often found as one line."""
    line = printed("A12150", 14, "Site", 2.8, "survey", exact=True)
    assert check(*line, DIGIT / 3) == ["A12150", "Site", "survey"]
    assert check(*printed("641,25", 13, "21%"), DIGIT) == ["641,25", "21%"]


@pytest.mark.parametrize("font", ["Helvetica", "Times-Roman", "Courier"])
def test_a_gap_is_seen_where_no_space_was_read(font):
    line = printed("Totaal", 13, "Btw", font=font, seen="TotaalBtw")
    assert check(*line, DIGIT) == ["Totaal", "Btw"]


@pytest.mark.parametrize("font", ["Helvetica", "Times-Roman"])
@pytest.mark.parametrize("unit", ["Rolle", "EMB", "kg", "Std."])
def test_a_number_ends_where_there_is_room_in_front_of_letters(unit, font):
    line = printed("10,000", 6, unit, font=font, seen=f"10,000{unit}")
    assert check(*line, DIGIT) == ["10,000", unit]


@pytest.mark.parametrize("font", ["Helvetica", "Times-Roman"])
@pytest.mark.parametrize(
    ("first", "second"), [("Mies", "GmbH"), ("Walsh", "Norris"), ("2026.", "Parts"), ("No:", "Ref")]
)
def test_a_word_begins_with_a_capital_where_there_is_room_in_front_of_it(first, second, font):
    line = printed("Invoice", 3, first, 6, second, font=font, seen=f"Invoice {first}{second}")
    assert check(*line, DIGIT) == ["Invoice", first, second]


@pytest.mark.parametrize("text", ["GmbH", "McFall", "USt-IdNr.", "H.No.", "D.P.R.", "iPhone"])
def test_a_capital_inside_of_a_word_belongs_to_it(text):
    assert [word.text for word in words_in(printed(text)[0])] == [text]


@pytest.mark.parametrize("text", ["500ml", "1HF", "12B", "3,5kg", "A4", "17B/2026", "2026-17A"])
def test_letters_right_behind_a_number_belong_to_it(text):
    assert [word.text for word in words_in(printed(text)[0])] == [text]


@pytest.mark.parametrize("font", ["Helvetica", "Times-Roman", "Courier"])
@pytest.mark.parametrize(
    "text",
    [
        "WWWiiiWWW",
        "Millwork",
        "1.111.111,11",
        "MwSt.-Satz",
        "www.example.com",
        "Rm.1",
        "ILLINOIS",
        "GB123456789",
        "L'Oréal",
        "Émetteur",
        "%IVA",
    ],
)
def test_a_word_is_not_taken_apart(text, font):
    assert [word.text for word in words_in(printed(text, font=font)[0])] == [text]


def test_all_letters_of_a_typewriter_take_the_same_room():
    """The ends of "till" are further away from its middle than those of narrow letters are."""
    line = printed("2", 12, "till", 6, "liquid", 12, "11.11", font="Courier", exact=True)
    assert check(*line, 0.1, TYPEWRITER) == ["2", "till", "liquid", "11.11"]


PAGE = ["Stainless steel bolts", "Printed manuals", "Consulting services", "1.250,00", "Total"]


@pytest.mark.parametrize("height", [12, 16, 20])
@pytest.mark.parametrize(
    ("font", "is_even"), [("Courier", True), ("Helvetica", False), ("Times-Roman", False)]
)
def test_the_letters_of_a_page_tell_whether_a_typewriter_printed_them(font, is_even, height):
    """In high boxes the recogniser takes few steps for a letter, and so sees them unevenly."""
    page = [printed(*text.split(), font=font, height=height)[0] for text in PAGE]
    contrast = typeface_of(page).contrast
    assert contrast < 0.25 if is_even else contrast > 0.4


def test_a_few_letters_do_not_tell_what_printed_them():
    assert typeface_of([printed("Consult", font="Courier")[0]]).contrast > 0.4
    assert typeface_of([]).contrast == pytest.approx(Typeface().contrast)


def test_a_typewriter_may_have_filled_in_a_form():
    """Each line tells what printed it, if it is long enough."""
    name = ["Willi", 6, "Litt", 6, "and", 6, "Mill", 6, "Ltd"]
    filled = printed(*name, font="Courier", exact=True)
    form = printed(*name, exact=True)
    typeface = typeface_of([printed(*text.split())[0] for text in PAGE] + [filled[0], form[0]])
    assert check(*filled, 0.5, typeface) == name[::2]
    assert check(*form, 1, typeface) == name[::2]


@pytest.mark.parametrize("height", [12, 16, 20])
def test_a_page_tells_how_wide_its_digits_are(height):
    page = [printed(*text.split(), height=height)[0] for text in PAGE]
    assert typeface_of(page).digit * height == pytest.approx(DIGIT, rel=0.12)


def seen_at(text, *steps):
    """A word of which only the steps between its characters are known."""
    places = [1.5]
    for step in steps:
        places.append(places[-1] + step)
    length = places[-1] + 1.5
    return ScannedLine(text, 0.97, tuple(place / length for place in places), 6 / length)


def test_a_short_word_that_was_seen_unevenly_leans_on_its_page():
    """One step is half a digit here, so three of them between two digits mean nothing."""
    page = [
        seen_at("63,636", 2, 2, 2, 2, 2),
        seen_at("59,500", 1, 2, 1, 1, 3),
        seen_at("100,000", 2, 2, 2, 1, 2, 2),
        seen_at("5,409", 2, 1, 2, 2),
    ]
    typeface = typeface_of(page)
    words = [[word.text for word in words_in(line, typeface)] for line in page]
    assert words == [["63,636"], ["59,500"], ["100,000"], ["5,409"]]


def test_a_gap_is_seen_on_a_page_whose_letters_are_seen_unevenly():
    page = [printed(*text.split(), height=20)[0] for text in PAGE]
    line, _, _ = printed("2", 14, "149,50", 13, "299,00", height=20, seen="2149,50299,00")
    texts = [word.text for word in words_in(line, typeface_of(page))]
    assert texts == ["2", "149,50", "299,00"]


@pytest.mark.parametrize("seen", ["TOTAL", "T O T A L", "TO T A L"])
def test_letters_that_are_spaced_out_stay_together(seen):
    line = printed("T", 6, "O", 6, "T", 6, "A", 6, "L", seen=seen)
    assert [word.text for word in words_in(line[0])] == ["TOTAL"]


def test_single_digits_in_different_columns_stay_apart():
    line = printed("2", 14, "0", 14, "5")
    assert [word.text for word in words_in(line[0])] == ["2", "0", "5"]
    line = printed("2", 6, "0")
    assert [word.text for word in words_in(line[0])] == ["2", "0"]


def test_a_line_of_one_character_is_as_wide_as_a_character():
    [word] = words_in(ScannedLine("7", 0.9, (0.5,), 1.0))
    assert word.text == "7"
    assert 0.2 < word.end - word.start < 0.6
    assert (word.start + word.end) / 2 == pytest.approx(0.5)


def test_words_stay_inside_of_their_line():
    words = words_in(ScannedLine("ab c", 0.9, (0.0, 0.1, 1.0), 0.2))
    assert words[0].start == 0
    assert words[-1].end == 1


def test_a_line_without_characters_has_no_words():
    assert words_in(ScannedLine("", 0.0, (), 0.1)) == []
