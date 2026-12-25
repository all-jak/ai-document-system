"""What the layouts of invoices have in common, and what they are drawn with."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from reportlab.pdfgen.canvas import Canvas

from evaluation.invoices import InvoiceSpec


@dataclass(frozen=True)
class Locale:
    faker: str
    currency: str
    symbol: str
    comma_decimals: bool
    date_formats: tuple[str, ...]
    tax_rates: tuple[str, ...]
    months: tuple[str, ...] = ()
    """Their names, for languages other than English. They replace ``%B`` and ``%b``."""


@dataclass(frozen=True)
class Layout:
    title: str
    """Where it comes from and how it can be recognised, in a few words."""
    draw: Callable[[Pen, InvoiceSpec], None]
    size: tuple[float, float]
    font: str
    body: float
    """The usual size of the text."""
    locale: Locale
    adjustable: bool = False
    """Whether it has room for a discount and a shipping charge."""
    two_taxes: bool = False
    """Whether it prints the taxes of two governments, and not what these come to."""


class Pen:
    """A canvas with a cursor measured from the top of the page."""

    def __init__(self, canvas: Canvas, size: tuple[float, float], font: str, body: float = 9.5):
        self.canvas, (self.width, self.height) = canvas, size
        self.font, self.body, self.y = font, body, 50.0
        bold = {
            "Helvetica": "Helvetica-Bold",
            "Times-Roman": "Times-Bold",
            "Courier": "Courier-Bold",
        }
        self.bold_font = bold[font]
        canvas.setPageSize(size)

    def text(
        self,
        x: float,
        value: str,
        *,
        y: float | None = None,
        size: float | None = None,
        bold: bool = False,
        right: bool = False,
    ) -> None:
        self.canvas.setFont(self.bold_font if bold else self.font, size or self.body)
        draw = self.canvas.drawRightString if right else self.canvas.drawString
        draw(x, self.height - (self.y if y is None else y), printable(value))

    def rule(self, x0: float, x1: float, y: float | None = None) -> None:
        at = self.height - (self.y if y is None else y)
        self.canvas.setLineWidth(0.5)
        self.canvas.line(x0, at, x1, at)

    def next_page(self) -> None:
        self.canvas.showPage()
        self.canvas.setPageSize((self.width, self.height))
        self.y = 50.0


def printable(text: str) -> str:
    # The built-in PDF fonts have no rupee sign; invoices there print "Rs." instead.
    return text.replace("₹", "Rs. ").encode("cp1252", "replace").decode("cp1252")
