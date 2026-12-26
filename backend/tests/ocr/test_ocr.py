import io

import cv2
import numpy as np
import pypdfium2 as pdfium
import pytest
from evaluation.synthetic import degrade, make_spec, render
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from docintel.pipeline.files import FileKind
from docintel.pipeline.layout import PageSource
from docintel.pipeline.ocr import read_image
from docintel.pipeline.reader import open_source
from tests.support.files import text_pdf
from tests.unit.test_image import back_of_a_page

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


MAIL = [
    "From: Oakline Paper, accounts department",
    "To: whoever pays the invoices",
    "Subject: Your invoice, please find it below",
    "Dear customer, thank you for your order. Please pay within the next thirty days.",
]


def test_an_invoice_pasted_into_a_letter_is_read_with_the_letter(clean, tmp_path):
    canvas = Canvas(str(tmp_path / "mail.pdf"), pagesize=(595, 842))
    for number, line in enumerate(MAIL):
        canvas.drawString(40, 810 - 14 * number, line)
    canvas.drawImage(ImageReader(clean), 60, 30, 495, 700)
    canvas.drawString(40, 15, "Sent from the accounts department")
    canvas.save()
    with open_source(tmp_path / "mail.pdf", FileKind.PDF) as source:
        page = source.read(1)
    rows = [row.text for row in page.rows()]
    assert rows[:4] == MAIL
    assert rows[-1] == "Sent from the accounts department"
    for text in expected_words():
        assert text in page.text
    assert page.is_scanned
    title = next(word for word in page.words if word.text == "INVOICE")
    assert 100 / 842 < title.y0 < 250 / 842


def test_a_small_name_that_is_only_on_the_logo_is_read(tmp_path):
    logo = Image.new("RGB", (900, 200), "white")
    ImageDraw.Draw(logo).text((60, 60), "OAKLINE PAPER LTD, 12 HIGH STREET", fill="black")
    canvas = Canvas(str(tmp_path / "logo.pdf"), pagesize=(595, 842))
    canvas.drawImage(ImageReader(logo), 30, 680, 535, 120)
    for number in range(20):
        canvas.drawString(60, 600 - 20 * number, "Fountain pens, blue, box of twelve 48.00")
    canvas.save()
    with open_source(tmp_path / "logo.pdf", FileKind.PDF) as source:
        page = source.read(1)
    assert page.rows()[0].text.startswith("OAKLINE PAPER LTD")
    assert page.source is PageSource.TEXT


def test_a_page_on_which_nothing_can_be_made_out_is_not_called_blank(clean, monkeypatch):
    """Somebody should look at it, because something is there."""
    monkeypatch.setattr("docintel.pipeline.ocr.MIN_SCORE", 1.1)
    page = read_image(as_array(clean), number=1)
    assert page.words == []
    assert "blank" not in page.warnings
    assert "illegible" in page.warnings
    assert page.is_hard_to_read


@pytest.mark.parametrize("sigma", [5, 12])
def test_a_page_that_is_too_blurred_to_read_is_called_illegible(clean, sigma):
    page = read_image(cv2.GaussianBlur(as_array(clean), (0, 0), sigma), number=1)
    assert "illegible" in page.warnings
    assert "blank" not in page.warnings


def test_a_page_of_which_most_can_be_read_is_not_illegible(clean):
    page = read_image(as_array(degrade(clean, seed=2, level="poor")), number=1)
    assert "illegible" not in page.warnings


def test_the_empty_back_of_a_page_is_blank_with_its_holes_and_shadows():
    page = read_image(back_of_a_page(), number=1)
    assert page.words == []
    assert "blank" in page.warnings
    assert not page.is_hard_to_read


def test_a_blank_page_yields_no_words():
    page = read_image(np.full((800, 600, 3), 255, np.uint8), number=1)
    assert page.words == []
    assert "blank" in page.warnings
