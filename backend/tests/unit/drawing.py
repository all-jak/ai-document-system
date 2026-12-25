"""Draw a page as text: every character is one cell of a fixed-width grid."""

from __future__ import annotations

import re
import textwrap

from docintel.pipeline.layout import Page, PageSource, Word

COLUMNS = 100
LINE = 0.018


def draw(text: str, number: int = 1, source: PageSource = PageSource.TEXT) -> Page:
    """Two or more spaces separate columns. Blank lines leave a gap."""
    words = [
        Word(
            text=match.group(),
            x0=match.start() / COLUMNS,
            y0=0.03 + row * LINE,
            x1=match.end() / COLUMNS,
            y1=0.03 + row * LINE + 0.013,
        )
        for row, line in enumerate(textwrap.dedent(text).strip("\n").splitlines())
        for match in re.finditer(r"\S+", line)
    ]
    return Page(number, 600, 850, source, words)
