"""Deciding what an uploaded file really is, before anything parses it."""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePath

from docintel.pipeline.errors import DocumentError

HEAD_BYTES = 4096
MAX_EXPANDED_BYTES = 500 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 10_000

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class FileKind(StrEnum):
    PDF = "pdf"
    IMAGE = "image"
    SPREADSHEET = "spreadsheet"
    CSV = "csv"


@dataclass(frozen=True)
class FileType:
    kind: FileKind
    media_type: str
    description: str


_BY_EXTENSION = {
    ".pdf": FileKind.PDF,
    ".jpg": FileKind.IMAGE,
    ".jpeg": FileKind.IMAGE,
    ".png": FileKind.IMAGE,
    ".tif": FileKind.IMAGE,
    ".tiff": FileKind.IMAGE,
    ".xlsx": FileKind.SPREADSHEET,
    ".xls": FileKind.SPREADSHEET,
    ".csv": FileKind.CSV,
}
SUPPORTED_EXTENSIONS = tuple(_BY_EXTENSION)

_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", FileType(FileKind.IMAGE, "image/png", "a PNG image")),
    (b"\xff\xd8\xff", FileType(FileKind.IMAGE, "image/jpeg", "a JPEG image")),
    (b"II*\0", FileType(FileKind.IMAGE, "image/tiff", "a TIFF image")),
    (b"MM\0*", FileType(FileKind.IMAGE, "image/tiff", "a TIFF image")),
    (b"PK\x03\x04", FileType(FileKind.SPREADSHEET, XLSX, "an Excel workbook")),
    (
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
        FileType(FileKind.SPREADSHEET, "application/vnd.ms-excel", "an Excel 97–2003 workbook"),
    ),
)


def _by_content(head: bytes) -> FileType | None:
    if b"%PDF-" in head[:1024]:
        return FileType(FileKind.PDF, "application/pdf", "a PDF")
    for signature, file_type in _SIGNATURES:
        if head.startswith(signature):
            return file_type
    looks_like_text = head.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\0" not in head
    return FileType(FileKind.CSV, "text/csv", "a text file") if looks_like_text else None


def identify(filename: str, head: bytes) -> FileType:
    """Check the extension against the first bytes of the file.

    Both have to agree. A mismatch is either a mistake worth telling the user
    about or an attempt to reach a parser that the extension does not suggest.
    """
    extension = PurePath(filename).suffix.lower()
    claimed = _BY_EXTENSION.get(extension)
    if claimed is None:
        raise DocumentError(
            "unsupported_type",
            f"{extension or 'Files without an extension'} can't be processed. "
            "Upload a PDF, JPG, PNG, TIFF, XLSX, XLS or CSV file.",
        )
    if not head:
        raise DocumentError("empty_file", "The file is empty.")
    actual = _by_content(head)
    if actual is None or actual.kind is not claimed:
        found = actual.description if actual else "something else"
        raise DocumentError(
            "type_mismatch", f"The file is named {extension}, but it contains {found}."
        )
    return actual


def check_archive(path: Path, max_bytes: int = MAX_EXPANDED_BYTES) -> None:
    """Refuse workbooks that are not workbooks, or that expand to an absurd size."""
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
    except zipfile.BadZipFile as error:
        raise DocumentError(
            "corrupt_file", "The workbook is damaged and can't be opened."
        ) from error
    if len(entries) > MAX_ARCHIVE_ENTRIES or sum(entry.file_size for entry in entries) > max_bytes:
        raise DocumentError("expands_too_much", "The workbook is too large once unpacked.")
    if not any(entry.filename.startswith("xl/") for entry in entries):
        raise DocumentError(
            "type_mismatch", "The file is named .xlsx, but it is not an Excel workbook."
        )
