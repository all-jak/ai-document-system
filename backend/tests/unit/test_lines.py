import numpy as np
import pytest

from docintel.pipeline.layout import Page, PageSource, Word
from docintel.pipeline.lines import group_lines


def box(x0, x1, y, height=0.02, warp=lambda x, y: y):
    """Corners from the top left, clockwise, after bending the page."""
    top, bottom = y - height / 2, y + height / 2
    return [
        [x0, warp(x0, top)],
        [x1, warp(x1, top)],
        [x1, warp(x1, bottom)],
        [x0, warp(x0, bottom)],
    ]


def receipt(warp, rows=8, pitch=0.03):
    """Labels on the left and short amounts on the right."""
    quads = []
    for row in range(rows):
        y = 0.3 + row * pitch
        quads += [box(0.1, 0.45, y, warp=warp), box(0.75, 0.88, y, warp=warp)]
    return np.array(quads)


@pytest.mark.parametrize(
    "warp",
    [
        lambda x, y: y,
        lambda x, y: y + 0.05 * (x - 0.5),  # one full row off from left to right
        lambda x, y: y - 0.06 * (x - 0.5),
        lambda x, y: y + (0.02 + 0.15 * (y - 0.4)) * (x - 0.5),  # seen at an angle
        lambda x, y: y + 0.08 * (x - 0.5) ** 2,  # curled paper
    ],
    ids=["flat", "tilted", "tilted the other way", "perspective", "curled"],
)
def test_rows_follow_the_paper(warp):
    lines = group_lines(receipt(warp))
    assert lines == [row for row in range(8) for _ in range(2)]


def test_boxes_in_the_same_column_never_share_a_line():
    quads = np.array([box(0.1, 0.4, 0.5), box(0.7, 0.8, 0.496), box(0.7, 0.8, 0.51)])
    lines = group_lines(quads)
    assert lines[1] != lines[2]
    assert lines[0] == lines[1]


def test_a_few_boxes_are_enough():
    assert group_lines(np.array([box(0.1, 0.2, 0.5)])) == [0]
    assert group_lines(np.empty((0, 4, 2))) == []


def test_pages_use_the_line_a_word_was_put_on():
    words = [
        Word("Total", 0.1, 0.50, 0.2, 0.52, line=1),
        Word("9.00", 0.8, 0.47, 0.9, 0.49, line=1),
        Word("Tax", 0.1, 0.47, 0.2, 0.49, line=0),
        Word("1.00", 0.8, 0.44, 0.9, 0.46, line=0),
    ]
    page = Page(1, 600, 800, PageSource.OCR, words)
    assert page.text == "Tax  1.00\nTotal  9.00"
    assert Page.from_json(page.to_json()) == page
