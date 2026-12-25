"""Write the files in ``samples/``: a small set to try the app with.

    uv run python -m evaluation.samples

All companies, people and amounts are made up. The set holds one of everything the app has
to cope with: clean files, scans, a bad photo, wrong sums, a duplicate, a damaged file, and
two pairs of files to compare with each other.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from evaluation.invoices import InvoiceSpec
from evaluation.synthetic import (
    degrade,
    make_spec,
    render,
    write_ledger,
    write_pdf,
    write_scan,
)

SAMPLES = Path(__file__).resolve().parents[2] / "samples"

SINGLE = make_spec(4001, "classic")
GERMAN = make_spec(4002, "german")
BATCH = [
    make_spec(seed, template, fault=fault)
    for seed, template, fault in (
        (4101, "classic", None),
        (4102, "strip", None),
        (4103, "boxed", None),
        (4104, "classic", "total"),
        (4105, "german", None),
        (4106, "strip", None),
        (4107, "classic", None),
        (4108, "boxed", "line"),
        (4109, "gst", None),
        (4110, "classic", None),
        (4111, "strip", "sum"),
        (4112, "german", None),
    )
]
SCANNED = make_spec(4201, "classic", fault="total")
WITHOUT_NUMBER = make_spec(4202, "strip", omit=("invoice_number",))
RECEIPT = make_spec(4203, "receipt")
GST = make_spec(4204, "gst")


def _with_total(spec: InvoiceSpec, more: str) -> InvoiceSpec:
    """The same invoice, but with other figures, as it would be after a typing mistake."""
    extra = Decimal(more)
    return replace(
        spec, subtotal=(spec.subtotal or Decimal(0)) + extra, total=(spec.total or 0) + extra
    )


# The supplier's copies and the ledger differ from the batch in a few known places.
COPIES = [*BATCH[1:4], _with_total(BATCH[4], "-12.50"), *BATCH[5:]]
BOOKED = [*BATCH[:9], *BATCH[10:], make_spec(4301, "classic")]
BOOKED[2] = _with_total(BOOKED[2], "90.00")
BOOKED[5] = replace(BOOKED[5], number=f"{BOOKED[5].number}-A")

PRINTED = [SINGLE, GERMAN, *BATCH, SCANNED, WITHOUT_NUMBER, RECEIPT, GST, *COPIES]
"""All that are on paper, so to speak. The others are rows of a list."""


def _write_scans(folder: Path) -> None:
    scanned = render([SCANNED], dpi=150)
    write_scan([degrade(page, 1) for page in scanned], folder / "scanned-invoice.pdf", 150)
    no_number = render([WITHOUT_NUMBER], dpi=150)
    write_scan([degrade(page, 2) for page in no_number], folder / "scan-without-number.tiff", 150)
    receipt = render([RECEIPT], dpi=170)
    write_scan([degrade(page, 3, "poor") for page in receipt], folder / "photo-of-receipt.jpg", 170)
    write_scan(render([GST], dpi=130), folder / "gst-invoice.png", 130)


def write(folder: Path = SAMPLES) -> None:
    folder.mkdir(exist_ok=True)
    write_pdf([SINGLE], folder / "single-invoice.pdf")
    write_pdf([GERMAN], folder / "rechnung.pdf")
    write_pdf(BATCH, folder / "invoice-batch.pdf")
    write_pdf([BATCH[0]], folder / "sent-twice.pdf")
    write_pdf(COPIES, folder / "supplier-copies.pdf")
    write_ledger(BOOKED, folder / "purchase-ledger.xlsx")
    _write_scans(folder)
    write_ledger([make_spec(seed, "boxed") for seed in range(4401, 4441)], folder / "bookings.csv")
    write_ledger([make_spec(seed, "strip") for seed in range(4501, 4509)], folder / "old-books.xls")
    whole = (folder / "single-invoice.pdf").read_bytes()
    (folder / "damaged.pdf").write_bytes(whole[: len(whole) // 3])


if __name__ == "__main__":
    write()
    for file in sorted(SAMPLES.iterdir()):
        print(f"{file.stat().st_size / 1024:8.0f} KB  {file.name}")
