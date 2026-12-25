import io

import numpy as np
import openpyxl
import pytest
from evaluation.synthetic import make_spec, render, write_ledger, write_pdf
from PIL import Image

from docintel.pipeline.errors import DocumentError
from docintel.pipeline.files import FileKind
from docintel.pipeline.layout import Page, PageSource, Word
from docintel.pipeline.reader import open_source
from docintel.pipeline.spreadsheet import page_of


def words(page: Page) -> str:
    return " ".join(word.text for word in page.words)


def test_a_digital_pdf_is_read_page_by_page(tmp_path):
    specs = [make_spec(seed, "classic") for seed in (1, 2, 3)]
    write_pdf(specs, tmp_path / "three.pdf")
    with open_source(tmp_path / "three.pdf", FileKind.PDF) as source:
        assert source.page_count == 3
        second = source.read(2)
    assert second.number == 2
    assert second.source is PageSource.TEXT
    assert specs[1].number in words(second)


def test_one_damaged_page_does_not_stop_the_others(tmp_path, monkeypatch):
    write_pdf([make_spec(seed, "classic") for seed in (1, 2, 3)], tmp_path / "three.pdf")
    raw = (tmp_path / "three.pdf").read_bytes()
    # Break the reference to the second page object, leaving the page tree in place.
    kids = raw.index(b"/Kids")
    start = raw.index(b"[", kids)
    refs = raw[start + 1 : raw.index(b"]", start)].split(b"R")
    broken = b" 999" + refs[1].strip()[len(refs[1].strip().split()[0]) :] + b" "
    damaged = raw.replace(refs[1] + b"R", broken.rjust(len(refs[1])) + b"R", 1)
    (tmp_path / "damaged.pdf").write_bytes(damaged)
    with open_source(tmp_path / "damaged.pdf", FileKind.PDF) as source:
        assert source.page_count == 3
        assert source.read(1).words
        with pytest.raises(DocumentError) as caught:
            source.read(2)
        assert caught.value.code == "corrupt_page"
        assert source.read(3).words


def test_a_multi_page_tiff_has_one_page_per_frame(tmp_path):
    frames = [Image.new("RGB", (400, 300), color) for color in ("white", "white")]
    frames[0].save(tmp_path / "fax.tiff", save_all=True, append_images=frames[1:])
    with open_source(tmp_path / "fax.tiff", FileKind.IMAGE) as source:
        assert source.page_count == 2
        assert source.image(2).shape == (300, 400, 3)


def test_page_images_are_limited_to_the_requested_size(tmp_path):
    write_pdf([make_spec(1, "classic")], tmp_path / "one.pdf")
    render([make_spec(1, "classic")], dpi=100)[0].save(tmp_path / "one.png")
    for name, kind in (("one.pdf", FileKind.PDF), ("one.png", FileKind.IMAGE)):
        with open_source(tmp_path / name, kind) as source:
            assert max(source.image(1, max_side=500).shape) == 500


def test_pages_outside_the_file_are_refused(tmp_path):
    write_pdf([make_spec(1, "classic")], tmp_path / "one.pdf")
    with open_source(tmp_path / "one.pdf", FileKind.PDF) as source:
        for number in (0, 2):
            with pytest.raises(IndexError):
                source.read(number)


def test_a_workbook_offers_its_sheets_as_rows_and_as_pages(tmp_path):
    book = openpyxl.Workbook()
    book.active.title = "Ledger"
    book.active.append(["Invoice No", "Supplier", "Total"])
    for index in range(450):
        book.active.append([f"INV-{index}", "Acme Ltd", index + 0.5])
    book.create_sheet("Notes").append(["Please pay on time"])
    book.save(tmp_path / "long.xlsx")
    with open_source(tmp_path / "long.xlsx", FileKind.SPREADSHEET) as source:
        labels = [source.read(number).label for number in range(1, source.page_count + 1)]
        assert labels == ["Ledger", "Ledger", "Ledger", "Notes"]
        assert {page: sheet.name for page, sheet in source.sheets.items()} == {
            1: "Ledger",
            4: "Notes",
        }
        for row in (1, 200, 201, 451):
            shown = words(source.read(page_of(1, row))).split()
            assert source.sheets[1].rows[row - 1][0].text.split()[-1] in shown


def test_sheets_have_no_picture(tmp_path):
    write_ledger([make_spec(1, "classic")], tmp_path / "ledger.xlsx")
    with (
        open_source(tmp_path / "ledger.xlsx", FileKind.SPREADSHEET) as source,
        pytest.raises(LookupError),
    ):
        source.image(1)


def test_other_files_have_no_sheets(tmp_path):
    write_pdf([make_spec(1, "classic")], tmp_path / "one.pdf")
    with open_source(tmp_path / "one.pdf", FileKind.PDF) as source:
        assert not source.sheets


def test_pages_survive_storage():
    page = Page(
        number=4,
        width=595.0,
        height=842.0,
        source=PageSource.OCR,
        words=[
            Word("Total", 0.1, 0.2, 0.15, 0.22, 0.97),
            Word("£9.00", 0.8, 0.2, 0.9, 0.22, 0.5),
            Word("Müller", 0.1, 0.3, 0.2, 0.32, 1.0, "B7"),
        ],
        label="Sheet1",
        ocr_confidence=0.93,
        warnings=("blurry",),
        turn=90,
        skew=-1.25,
    )
    assert Page.from_json(page.to_json()) == page


def test_stored_words_are_compact():
    page = Page(1, 10, 10, PageSource.TEXT, [Word("a", 1 / 3, 1 / 3, 2 / 3, 2 / 3)])
    assert page.to_json()["words"] == [["a", 0.33333, 0.33333, 0.66667, 0.66667]]


def test_an_image_page_is_loaded_from_any_supported_format(tmp_path):
    picture = Image.fromarray(np.full((60, 80, 3), 255, np.uint8))
    for suffix in ("jpg", "png", "tiff"):
        buffer = io.BytesIO()
        picture.save(buffer, {"jpg": "JPEG", "png": "PNG", "tiff": "TIFF"}[suffix])
        (tmp_path / f"scan.{suffix}").write_bytes(buffer.getvalue())
        with open_source(tmp_path / f"scan.{suffix}", FileKind.IMAGE) as source:
            assert source.image(1).shape == (60, 80, 3)
