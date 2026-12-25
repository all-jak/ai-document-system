import zipfile

import pytest

from docintel.pipeline.errors import DocumentError
from docintel.pipeline.files import FileKind, check_archive, identify

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\0" * 32
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 32


@pytest.mark.parametrize(
    ("name", "head", "kind"),
    [
        ("a.pdf", b"%PDF-1.7\n", FileKind.PDF),
        ("junk-before-header.pdf", b"\n\n%PDF-1.4\n", FileKind.PDF),
        ("a.PNG", PNG, FileKind.IMAGE),
        ("a.jpeg", JPEG, FileKind.IMAGE),
        ("a.tif", b"II*\0" + b"\0" * 8, FileKind.IMAGE),
        ("a.tiff", b"MM\0*" + b"\0" * 8, FileKind.IMAGE),
        ("a.xlsx", b"PK\x03\x04" + b"\0" * 32, FileKind.SPREADSHEET),
        ("a.xls", OLE, FileKind.SPREADSHEET),
        ("a.csv", b"Invoice No,Total\n1,2\n", FileKind.CSV),
        ("latin.csv", "Société;Total\n".encode("cp1252"), FileKind.CSV),
    ],
)
def test_recognises_supported_files_by_content(name, head, kind):
    assert identify(name, head).kind is kind


def test_an_image_saved_under_another_image_extension_is_accepted():
    assert identify("photo.jpg", PNG).media_type == "image/png"


@pytest.mark.parametrize(
    ("name", "head", "code"),
    [
        ("a.pdf", PNG, "type_mismatch"),
        ("a.csv", b"MZ\x90\0\x03\0\0\0", "type_mismatch"),
        ("a.xlsx", b"%PDF-1.7", "type_mismatch"),
        ("a.exe", b"MZ", "unsupported_type"),
        ("noextension", b"%PDF-1.7", "unsupported_type"),
        ("a.pdf", b"", "empty_file"),
    ],
)
def test_rejects_disguised_unsupported_and_empty_files(name, head, code):
    with pytest.raises(DocumentError) as caught:
        identify(name, head)
    assert caught.value.code == code


def test_a_workbook_that_expands_enormously_is_refused(tmp_path):
    bomb = tmp_path / "bomb.xlsx"
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", "<workbook/>")
        archive.writestr("xl/worksheets/sheet1.xml", b"0" * 30_000_000)
    with pytest.raises(DocumentError) as caught:
        check_archive(bomb, max_bytes=10_000_000)
    assert caught.value.code == "expands_too_much"


def test_a_zip_that_is_not_a_workbook_is_refused(tmp_path):
    other = tmp_path / "other.xlsx"
    with zipfile.ZipFile(other, "w") as archive:
        archive.writestr("word/document.xml", "<w/>")
    with pytest.raises(DocumentError) as caught:
        check_archive(other)
    assert caught.value.code == "type_mismatch"
