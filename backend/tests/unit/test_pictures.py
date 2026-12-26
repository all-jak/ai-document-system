"""Pictures on pages that have text of their own."""

import numpy as np
import pytest
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from docintel.pipeline import reader
from docintel.pipeline.files import FileKind
from docintel.pipeline.layout import Page, PageSource, Word
from docintel.pipeline.pdf import open_pdf, read_pictures
from docintel.pipeline.pictures import MARGIN, add
from docintel.pipeline.reader import open_source

A4 = (595, 842)
LETTER = [f"Line {number} of a letter about nothing in particular" for number in range(1, 9)]


def _picture(width=400, height=200, ink="navy"):
    """Ink with a margin of a tenth on every side."""
    picture = Image.new("RGB", (width, height), "white")
    edges = (width // 10, height // 10, width - width // 10, height - height // 10)
    ImageDraw.Draw(picture).rectangle(edges, fill=ink)
    return ImageReader(picture)


@pytest.fixture
def make_pdf(tmp_path):
    def make(*pages, rotate=0):
        target = tmp_path / "made.pdf"
        canvas = Canvas(str(target), pagesize=A4)
        for draw in pages:
            canvas.setPageRotation(rotate)
            canvas.setFont("Helvetica", 11)
            for number, line in enumerate(LETTER):
                canvas.drawString(60, 500 - 14 * number, line)
            draw(canvas)
            canvas.showPage()
        canvas.save()
        return target

    return make


def _found(path):
    with open_pdf(path) as document:
        return read_pictures(document, 1)


def _in_a_form(canvas):
    canvas.beginForm("logo")
    canvas.drawImage(_picture(), 0, 0, 100, 50)
    canvas.endForm()
    canvas.translate(300, 700)
    canvas.scale(2, 2)
    canvas.doForm("logo")


@pytest.mark.parametrize(
    "draw",
    [lambda c: c.drawImage(_picture(), 300, 700, 200, 100), _in_a_form],
    ids=["on the page", "in a form that is drawn at twice its size"],
)
def test_a_picture_comes_with_its_place_and_without_the_text_on_it(make_pdf, draw):
    [(place, image)] = _found(
        make_pdf(lambda c: (draw(c), c.setFillColorRGB(1, 1, 1), c.drawString(5, 5, "Over it")))
    )
    x0, y0, x1, y1 = place
    assert (x0 * 595, x1 * 595) == pytest.approx((320 - MARGIN, 480 + MARGIN), abs=2)
    assert (y0 * 842, y1 * 842) == pytest.approx((52 - MARGIN, 132 + MARGIN), abs=2)
    height, width = image.shape[:2]
    assert width == pytest.approx((x1 - x0) * 595 * 200 / 72, abs=4)
    assert height == pytest.approx((y1 - y0) * 842 * 200 / 72, abs=4)
    middle = image[height // 4 : -height // 4, width // 4 : -width // 4]
    assert np.ptp(middle.reshape(-1, 3), axis=0).max() == 0


def test_the_place_is_that_on_the_page_as_it_is_shown(make_pdf):
    path = make_pdf(lambda c: c.drawImage(_picture(), 0, 0, 200, 100), rotate=90)
    [(place, image)] = _found(path)
    assert place[0] < 0.05
    assert place[1] < 0.05
    assert image.shape[0] > image.shape[1]


@pytest.mark.parametrize(
    "draw",
    [
        lambda c: None,
        lambda c: c.drawImage(_picture(40, 40), 60, 700, 12, 12),
        lambda c: (
            c.drawImage(_picture(), 300, 700, 200, 100),
            c.setFillColorRGB(1, 1, 1),
            c.rect(290, 690, 220, 120, stroke=0, fill=1),
        ),
        lambda c: c.drawImage(_picture(ink=(245, 245, 245)), 300, 700, 200, 100),
    ],
    ids=["none", "a symbol", "covered", "too pale to see"],
)
def test_what_holds_no_text_that_can_be_seen_is_left_out(make_pdf, draw):
    assert _found(make_pdf(draw)) == []


def test_a_picture_that_was_cut_into_strips_is_one(make_pdf):
    def in_strips(canvas):
        for number in range(8):
            canvas.drawImage(_picture(400, 20), 100, 600 + 10 * number, 200, 10)

    [(place, _)] = _found(make_pdf(in_strips))
    assert (place[3] - place[1]) * 842 == pytest.approx(80 + 2 * MARGIN, abs=4)


def test_pictures_that_stand_apart_are_read_one_by_one(make_pdf):
    """A logo and a code in opposite corners would otherwise be as much work as a whole page."""

    def apart(canvas):
        canvas.drawImage(_picture(), 30, 760, 100, 50)
        canvas.drawImage(_picture(200, 200), 500, 30, 60, 60)
        canvas.drawImage(_picture(200, 200), 505, 35, 60, 60)

    assert len(_found(make_pdf(apart))) == 2


def test_a_picture_that_was_drawn_twice_is_found(make_pdf):
    def twice(canvas):
        for _ in range(2):
            canvas.drawImage(_picture(), 300, 700, 200, 100)

    assert len(_found(make_pdf(twice))) == 1


def test_a_single_line_of_text_is_no_symbol(make_pdf):
    [(place, _)] = _found(make_pdf(lambda c: c.drawImage(_picture(600, 30), 60, 700, 130, 7)))
    assert (place[3] - place[1]) * 842 < 7 + 2 * MARGIN


def test_many_pictures_are_read_in_one_go(make_pdf):
    def many(canvas):
        for number in range(12):
            x, y = 40 + 180 * (number % 3), 560 + 70 * (number // 3)
            canvas.drawImage(_picture(100, 50), x, y, 80, 40)

    [(place, _)] = _found(make_pdf(many))
    assert (place[2] - place[0]) * 595 > 400
    assert (place[3] - place[1]) * 842 > 200


# --- Adding what was read on them ----------------------------------------------


def _line(text, y, *, x=0.1, certainty=1.0, line=None):
    """Words of a tenth of the width each."""
    return [
        Word(word, x + 0.1 * n, y, x + 0.1 * n + 0.09, y + 0.02, certainty, line=line)
        for n, word in enumerate(text.split())
    ]


def _digital(*lines):
    return Page(3, 600, 800, PageSource.TEXT, [word for line in lines for word in line])


def _read(*texts, **others):
    """What OCR found on a picture, whose lines are a tenth of its height apart."""
    words = []
    for number, text in enumerate(texts):
        words += _line(text, 0.1 * number, certainty=0.97, line=number)
    return Page(1, 400, 300, PageSource.OCR, words, ocr_confidence=0.97, digit=0.5, **others)


def test_the_lines_of_a_picture_stand_between_those_above_and_below_it():
    page = _digital(_line("Dear customer", 0.1), _line("Kind regards", 0.8))
    both = add(page, [((0.2, 0.3, 0.8, 0.7), _read("Oakline Paper", "Invoice 1001"))])
    assert [row.text for row in both.rows()] == [
        "Dear customer",
        "Oakline Paper",
        "Invoice 1001",
        "Kind regards",
    ]
    assert both.number == 3
    oakline = next(word for word in both.words if word.text == "Oakline")
    assert (oakline.x0, oakline.y0) == pytest.approx((0.2 + 0.6 * 0.1, 0.3))
    assert oakline.confidence == 0.97


def test_a_logo_does_not_make_a_scan_of_a_digital_page():
    page = _digital(*(_line("Many words on every line", 0.1 * n) for n in range(2, 9)))
    both = add(page, [((0.1, 0.02, 0.4, 0.1), _read("Oakline"))])
    assert both.source is PageSource.TEXT
    assert both.ocr_confidence is None
    assert both.rows()[0].text == "Oakline"


def test_a_page_that_consists_mostly_of_a_scan_is_one():
    page = _digital(_line("Dear customer", 0.1))
    scan = _read(*(["Many words on every line"] * 6), warnings=("blurry",))
    both = add(page, [((0.1, 0.02, 0.4, 0.04), _read("Logo")), ((0.1, 0.3, 0.9, 0.9), scan)])
    assert both.source is PageSource.OCR
    assert both.ocr_confidence == pytest.approx(0.97)
    assert both.warnings == ("blurry",)
    assert both.digit == 0.5


def test_a_page_whose_pictures_say_nothing_stays_as_it_is():
    page = _digital(_line("Dear customer", 0.1))
    assert add(page, []) is page
    assert add(page, [((0.1, 0.3, 0.9, 0.9), _read())]) is page


def test_what_was_printed_over_a_part_of_the_picture_replaces_it():
    page = _digital(_line("Total 95.00", 0.35))
    under = _read("Total 90.00", "", "", "", "Thank you")
    both = add(page, [((0.0, 0.35, 1.0, 1.0), under)])
    assert [row.text for row in both.rows()] == ["Total 95.00", "Thank you"]


def test_large_letters_across_a_picture_do_not_hide_what_is_on_it():
    page = _digital([Word("PAID", 0.1, 0.3, 0.9, 0.6)])
    both = add(page, [((0.0, 0.3, 1.0, 1.0), _read("Oakline Paper", "Invoice 1001"))])
    assert "Invoice 1001" in both.text


def test_words_of_a_tilted_picture_are_placed_where_they_can_be_seen():
    """They are read on a copy that was levelled."""
    page = _digital(_line("Dear customer", 0.05))
    word = Word("Total", 0.9, 0.49, 0.99, 0.51, 0.97, line=0)
    level = Page(1, 400, 400, PageSource.OCR, [word], ocr_confidence=0.97, skew=5.0)
    both = add(page, [((0.0, 0.0, 1.0, 1.0), level)])
    # The copy was turned counter-clockwise, so on the page the right side is lower.
    assert both.words[-1].middle == pytest.approx(0.5 + 0.445 * np.sin(np.radians(5)), abs=0.002)


# --- Reading whole pages ---------------------------------------------------------


@pytest.fixture
def readings(monkeypatch):
    """The sizes of what was given to OCR, which answers with a number for each."""
    seen = []

    def read_image(image, number, threads):
        seen.append(image.shape)
        return _read(f"Picture{len(seen)}")

    monkeypatch.setattr(reader, "_read_image", read_image)
    return seen


def test_a_digital_page_comes_with_the_text_of_its_pictures(make_pdf, readings):
    path = make_pdf(lambda c: c.drawImage(_picture(), 300, 700, 200, 100))
    with open_source(path, FileKind.PDF) as source:
        page = source.read(1)
    assert [row.text for row in page.rows()] == ["Picture1", *LETTER]


def test_the_same_letterhead_is_read_only_once(make_pdf, readings):
    def letterhead(canvas):
        canvas.drawImage(_picture(), 300, 700, 200, 100)

    def another(canvas):
        canvas.drawImage(_picture(ink="black"), 300, 700, 200, 100)

    with open_source(make_pdf(letterhead, letterhead, another), FileKind.PDF) as source:
        first_lines = [source.read(number).rows()[0].text for number in (1, 2, 3)]
    assert first_lines == ["Picture1", "Picture1", "Picture2"]


def test_a_page_without_pictures_needs_no_ocr(make_pdf, readings):
    with open_source(make_pdf(lambda c: None), FileKind.PDF) as source:
        source.read(1)
    assert readings == []
