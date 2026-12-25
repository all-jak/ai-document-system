"""How the lines that were recognised on an image become a page."""

from types import SimpleNamespace

import numpy as np
import pytest

from docintel.pipeline import ocr
from docintel.pipeline.image import Prepared, Quality
from docintel.pipeline.scanned import ScannedLine

WIDTH, HEIGHT = 1654, 2339


@pytest.fixture
def read(monkeypatch):
    def page(*lines, turn=0):
        """Lines as (text, left, top, right, bottom, middles of the characters)."""
        quads, readings = [], []
        for text, x0, y0, x1, y1, middles in lines:
            quads.append([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
            height = (y1 - y0) * HEIGHT / ((x1 - x0) * WIDTH)
            readings.append(ScannedLine(text, 0.99, middles, height))
        found = (np.array(quads, dtype=np.float64), readings, turn)
        monkeypatch.setattr(ocr, "_recognise", lambda image, threads: found)
        monkeypatch.setattr(
            ocr, "prepare", lambda image: Prepared(image, 0.0, Quality(1.0, 1.0, 0.0, ()))
        )
        return ocr.read_image(np.zeros((HEIGHT, WIDTH, 3), np.uint8), number=1)

    return page


NUMBER = ("40,00", 0.4864, 0.6772, 0.5360, 0.6913, (0.168, 0.369, 0.503, 0.637, 0.771))
UNIT = ("UN", 0.5281, 0.6772, 0.5668, 0.6913, (0.559, 0.816))
PRICE = ("359,20", 0.6393, 0.6764, 0.6931, 0.6905, (0.154, 0.34, 0.463, 0.587, 0.711, 0.896))


def test_a_word_is_as_wide_as_its_text_and_not_as_its_box(read):
    [word] = read(NUMBER).words
    assert word.x0 == pytest.approx(0.4907, abs=0.001)
    assert word.x1 == pytest.approx(0.5284, abs=0.001)
    assert (word.y0, word.y1) == (0.6772, 0.6913)


def test_a_page_tells_how_wide_its_letters_are(read):
    page = read(NUMBER, UNIT, PRICE)
    height = (NUMBER[4] - NUMBER[2]) * HEIGHT
    assert page.digit * height == pytest.approx(14.5, abs=0.5)  # dots of the picture
    [row] = page.rows()
    assert [segment.text for segment in row.segments] == ["40,00", "UN", "359,20"]


def test_texts_whose_boxes_overlap_stay_on_their_line(read):
    """A box reaches beyond its text, and so into that of the next column."""
    page = read(NUMBER, UNIT, PRICE)
    assert [row.text.split() for row in page.rows()] == [["40,00", "UN", "359,20"]]


def test_the_wide_characters_of_chinese_print_become_ordinary_ones():
    """The recogniser knows both, and sometimes takes one for the other."""
    text = "Total（EUR）：1，250.00"
    places = SimpleNamespace(word_cols=[list(range(len(text)))], line_txt_len=len(text))
    found = SimpleNamespace(txts=(text,), scores=(0.99,), word_results=(places,))
    engine = SimpleNamespace(recognize_txt=lambda crops: found)
    quad = np.array([[[10, 10], [200, 10], [200, 30], [10, 30]]], dtype=np.float32)
    [line] = ocr._read(engine, np.zeros((60, 220, 3), np.uint8), quad, 0)
    assert line.text == "Total(EUR):1,250.00"
