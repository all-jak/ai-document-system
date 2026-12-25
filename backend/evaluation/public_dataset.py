"""Download the labelled public documents used for the external accuracy check.

Three sources, none of them created for this project:

* ``katanaml-org/invoices-donut-data-v1`` (MIT): full-page invoice scans with
  header, line-item and summary labels.
* ``naver-clova-ix/cord-v2`` (CC-BY-4.0): photographs of real till receipts with
  item, subtotal, tax and total labels.
* FATURA (CC-BY-4.0, https://zenodo.org/records/10371464): pictures of made-up
  invoices in fifty layouts, with the texts of their parts.

Images are cached under ``evaluation/.cache`` and are not committed.
"""

from __future__ import annotations

import argparse
import concurrent.futures as futures
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Buffer, Sequence
from pathlib import Path

ROWS_URL = "https://datasets-server.huggingface.co/rows"
CACHE = Path(__file__).parent / ".cache" / "public"
SOURCES = {
    "invoices": "katanaml-org/invoices-donut-data-v1",
    "receipts": "naver-clova-ix/cord-v2",
}
ARCHIVE = "https://zenodo.org/api/records/10371464/files/FATURA2.zip/content"
ARCHIVE_SIZE = 690_717_658
AT_ONCE = 100_000
"""How much of the archive is fetched in one go, which is enough for a picture."""
TEST_LAYOUTS = (2, 4, 7, 10, 12, 25, 32, 39, 49, 50)
"""Those of the fifty layouts that the authors of the set keep for testing."""
PAUSES = (5, 15, 30, 60, 120)
"""Seconds to wait before asking again. The server only answers so many requests in a while."""


def get(url: str, pauses: Sequence[float] = PAUSES, part: range | None = None) -> bytes:
    request = urllib.request.Request(url)
    if part is not None:
        request.add_header("Range", f"bytes={part.start}-{part.stop - 1}")
    for pause in (*pauses, None):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                if part is not None and response.status != 206:
                    raise RuntimeError(f"{url} can only be fetched as a whole")
                return response.read()
        except urllib.error.HTTPError as error:
            with error:
                reason = f"{error.code} {error.read(300).decode(errors='replace')}"
            may_change = error.code == 429 or error.code >= 500
        except OSError as error:
            may_change, reason = True, str(error)
        if pause is None or not may_change:
            raise RuntimeError(f"{url} could not be fetched: {reason}")
        time.sleep(pause)
    raise AssertionError("unreachable")


def _rows(dataset: str, split: str, offset: int, length: int) -> list[dict]:
    query = urllib.parse.urlencode(
        {
            "dataset": dataset,
            "config": "default",
            "split": split,
            "offset": offset,
            "length": length,
        }
    )
    return json.loads(get(f"{ROWS_URL}?{query}"))["rows"]


def _from_rows(source: str, split: str, limit: int, folder: Path) -> list[dict]:
    pages = [(offset, min(20, limit - offset)) for offset in range(0, limit, 20)]

    def fetch_page(page: tuple[int, int]) -> list[dict]:
        return _rows(SOURCES[source], split, *page)

    def save(row: dict) -> dict:
        image = row["row"]["image"]
        suffix = Path(urllib.parse.urlparse(image["src"]).path).suffix or ".jpg"
        target = folder / f"{split}-{row['row_idx']:04d}{suffix}"
        if not target.exists():
            target.write_bytes(get(image["src"]))
        return {
            "id": f"{source}-{split}-{row['row_idx']:04d}",
            "file": target.name,
            "label": json.loads(row["row"]["ground_truth"])["gt_parse"],
        }

    with futures.ThreadPoolExecutor(4) as pool:
        rows = [row for page in pool.map(fetch_page, pages) for row in page]
        return sorted(pool.map(save, rows), key=lambda item: item["id"])


class _Remote(io.RawIOBase):
    """A file on a server, of which only those parts are fetched that are read."""

    def __init__(self, url: str, size: int) -> None:
        self.url, self.size, self.at = url, size, 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = io.SEEK_SET, /) -> int:
        start = {io.SEEK_SET: 0, io.SEEK_CUR: self.at, io.SEEK_END: self.size}[whence]
        self.at = start + offset
        return self.at

    def readinto(self, buffer: Buffer, /) -> int:
        target = memoryview(buffer)
        part = range(self.at, min(self.at + len(target), self.size))
        data = get(self.url, part=part) if part else b""
        target[: len(data)] = data
        self.at += len(data)
        return len(data)


def _from_archive(split: str, limit: int, folder: Path) -> list[dict]:
    """The first invoice of each layout, then the second of each, and so on."""
    others = tuple(number for number in range(1, 51) if number not in TEST_LAYOUTS)
    layouts = {"train": others, "test": TEST_LAYOUTS}[split]
    chosen = sorted([(layout, number) for number in range(200) for layout in layouts][:limit])
    names = [f"Template{layout}_Instance{number}" for layout, number in chosen]
    places = {".jpg": "images", ".json": "Annotations/Original_Format"}
    missing = [
        f"{place}/{name}{suffix}"
        for name in names
        for suffix, place in places.items()
        if not (folder / f"{name}{suffix}").exists()
    ]
    if missing:
        remote = io.BufferedReader(_Remote(ARCHIVE, ARCHIVE_SIZE), AT_ONCE)
        with zipfile.ZipFile(remote) as archive:
            for file in missing:
                data = archive.read(f"invoices_dataset_final/{file}")
                (folder / Path(file).name).write_bytes(data)
    return [
        {
            "id": f"layouts-{split}-{name}",
            "file": f"{name}.jpg",
            "label": json.loads((folder / f"{name}.json").read_text(encoding="utf-8")),
        }
        for name in names
    ]


def fetch(source: str, split: str, limit: int) -> Path:
    """Fetch ``limit`` labelled images and return the folder holding them."""
    folder = CACHE / source / split
    folder.mkdir(parents=True, exist_ok=True)
    if source == "layouts":
        labels = _from_archive(split, limit, folder)
    else:
        labels = _from_rows(source, split, limit, folder)
    (folder / "labels.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in labels), encoding="utf-8"
    )
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", choices=(*SOURCES, "layouts"))
    parser.add_argument("--split", default="test")
    parser.add_argument("--limit", type=int, default=26)
    args = parser.parse_args()
    started = time.perf_counter()
    path = fetch(args.source, args.split, args.limit)
    count = sum(1 for _ in (path / "labels.jsonl").open(encoding="utf-8"))
    print(f"{args.source}/{args.split}: {count} documents in {time.perf_counter() - started:.1f}s")
