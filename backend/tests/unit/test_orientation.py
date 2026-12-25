"""Which way up a page is, when the orientation model is not sure."""

from types import SimpleNamespace

import numpy as np
import pytest

from docintel.pipeline.ocr import _page_turn, _read_lines

WIDTH, HEIGHT = 200, 20


class Reader:
    """Stands in for the models. Text is legible only with its dark end on the left."""

    def __init__(self, votes=(), certainty=0.76):
        self.votes = votes
        self.certainty = certainty
        self.readings = 0

    def cls_and_rotate(self, lines):
        return lines, SimpleNamespace(cls_res=[(vote, 0.8) for vote in self.votes])

    def recognize_txt(self, lines):
        self.readings += 1
        dark_left = [line[:, :20].mean() < line[:, -20:].mean() for line in lines]
        texts = ["sense" if upright else "nonsense" for upright in dark_left]
        return SimpleNamespace(
            txts=texts,
            scores=[self.certainty if upright else 0.58 for upright in dark_left],
            word_results=[
                SimpleNamespace(word_cols=[[*range(1, len(text) + 1)]], line_txt_len=10)
                for text in texts
            ],
        )


def page_of_lines(count, upside_down=False):
    line = np.tile(np.linspace(0, 255, WIDTH, dtype=np.uint8), (HEIGHT, 1))
    image = np.dstack([np.vstack([line] * count)] * 3)
    if upside_down:
        image = image[::-1, ::-1].copy()
    corners = np.array([[0, 0], [WIDTH, 0], [WIDTH, HEIGHT], [0, HEIGHT]], np.float32)
    return image, np.stack([corners + np.array([0, HEIGHT * index]) for index in range(count)])


@pytest.mark.parametrize(("upside_down", "turn"), [(False, 0), (True, 180)])
@pytest.mark.parametrize("votes", [["180"] * 7 + ["0"] * 5, ["0"] * 7 + ["180"] * 5])
def test_reading_both_ways_settles_a_split_vote(votes, upside_down, turn):
    image, quads = page_of_lines(12, upside_down)
    assert _page_turn(Reader(votes), image, quads.astype(np.float32)) == turn


def test_a_clear_vote_is_final():
    image, quads = page_of_lines(12)
    reader = Reader(["180"] * 11 + ["0"])
    assert _page_turn(reader, image, quads.astype(np.float32)) == 180
    assert reader.readings == 0  # both ways would be wasted time


@pytest.mark.parametrize(("upside_down", "turn"), [(False, 0), (True, 180)])
@pytest.mark.parametrize("voted", [0, 180])
def test_a_page_that_makes_no_sense_is_also_read_the_other_way_round(voted, upside_down, turn):
    """Faded print can win a clear vote for the wrong side."""
    image, quads = page_of_lines(12, upside_down)
    readings, chosen = _read_lines(Reader(), image, quads.astype(np.float32), voted)
    assert chosen == turn
    assert {(reading.text, reading.certainty) for reading in readings} == {("sense", 0.76)}


def test_a_legible_page_is_read_only_once():
    image, quads = page_of_lines(12)
    reader = Reader(certainty=0.95)
    assert _read_lines(reader, image, quads.astype(np.float32), 0)[1] == 0
    assert reader.readings == 1


def test_every_character_has_its_place_in_the_line():
    image, quads = page_of_lines(1)
    [reading], _ = _read_lines(Reader(certainty=0.95), image, quads.astype(np.float32), 0)
    assert reading.text == "sense"
    assert reading.middles == pytest.approx((0.15, 0.25, 0.35, 0.45, 0.55))
    assert reading.height == pytest.approx(HEIGHT / WIDTH)
