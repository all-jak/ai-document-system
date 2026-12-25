import io

import numpy as np
import pypdfium2 as pdfium
import pytest
from evaluation.synthetic import degrade, make_spec, render
from reportlab.pdfgen.canvas import Canvas

from docintel.pipeline.layout import PageSource
from docintel.pipeline.ocr import read_image
from tests.support.files import text_pdf

pytestmark = pytest.mark.ocr
SPEC = make_spec(11, "classic", lines=3)


def as_array(image):
    return np.asarray(image)[:, :, ::-1].copy()


@pytest.fixture(scope="module")
def clean():
    return render([SPEC], dpi=150)[0]


def expected_words():
    return [SPEC.number, SPEC.supplier.name, SPEC.money(SPEC.total), SPEC.items[0].description]


def test_reads_a_clean_scan(clean):
    page = read_image(as_array(clean), number=4)
    assert page.source is PageSource.OCR
    assert page.number == 4
    assert page.ocr_confidence > 0.9
    for text in expected_words():
        assert text in page.text


def test_reads_a_dim_blurred_and_tilted_photograph(clean):
    page = read_image(as_array(degrade(clean, seed=2, level="poor")), number=1)
    assert SPEC.number in page.text
    assert SPEC.money(SPEC.total) in page.text


@pytest.mark.parametrize("turned", [90, 180, 270])
def test_turns_a_sideways_or_upside_down_page_upright(clean, turned):
    page = read_image(as_array(clean.rotate(turned, expand=True)), number=1)
    assert SPEC.number in page.text
    assert page.turn != 0
    title = next(word for word in page.words if word.text == "INVOICE")
    assert title.y0 < 0.2


# In this typeface the orientation model takes several of these for upside-down text.
SHORT_NUMBERS = ["8", "1", "6", "9,80", "8,000", "0,99", "86,90", "98,60", "88,97", "600", "1,00"]


@pytest.fixture(scope="module")
def number_column():
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=(595, 420))
    canvas.setFont("Courier-Bold", 9)
    canvas.drawString(50, 390, "Statement of goods delivered during the month of May")
    canvas.drawString(50, 370, "Every amount below is printed the right way up")
    for index, number in enumerate(SHORT_NUMBERS):
        canvas.drawString(50, 340 - index * 24, f"Article {index + 1} of the order")
        canvas.drawRightString(450, 340 - index * 24, number)
    canvas.save()
    with pdfium.PdfDocument(buffer.getvalue()) as document:
        return document[0].render(scale=200 / 72).to_pil().convert("RGB")


@pytest.mark.parametrize("turned", [0, 180])
def test_short_numbers_follow_the_orientation_of_the_page(number_column, turned):
    page = read_image(as_array(number_column.rotate(turned)), number=1)
    assert [row.segments[-1].text for row in page.rows()[2:]] == SHORT_NUMBERS


def test_a_single_line_on_a_page_is_read():
    with pdfium.PdfDocument(text_pdf(["Total: 1,250.00 EUR"])) as document:
        image = document[0].render(scale=200 / 72).to_pil().convert("RGB")
    page = read_image(as_array(degrade(image, seed=1)), number=1)
    assert page.text == "Total: 1,250.00 EUR"
    assert not page.is_hard_to_read


def test_a_page_on_which_nothing_can_be_made_out_is_not_called_blank(clean, monkeypatch):
    """Somebody should look at it, because something is there."""
    monkeypatch.setattr("docintel.pipeline.ocr.MIN_SCORE", 1.1)
    page = read_image(as_array(clean), number=1)
    assert page.words == []
    assert "blank" not in page.warnings
    assert page.is_hard_to_read


def test_a_blank_page_yields_no_words():
    page = read_image(np.full((800, 600, 3), 255, np.uint8), number=1)
    assert page.words == []
    assert "blank" in page.warnings
