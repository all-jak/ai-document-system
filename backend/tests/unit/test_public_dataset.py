"""Fetching the public documents from a server that refuses now and then."""

import io
import json
import random
import re
import threading
import zipfile
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from evaluation import public_dataset
from evaluation.public_dataset import fetch, get

HANGS_UP = 0


class Refusing(HTTPServer):
    def __init__(self) -> None:
        self.refusals: list[int] = []
        self.requests = 0
        self.content = b"here it is"
        self.sent = 0
        super().__init__(("127.0.0.1", 0), Answer)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}/rows"


class Answer(BaseHTTPRequestHandler):
    server: Refusing

    def do_GET(self) -> None:
        self.server.requests += 1
        status = self.server.refusals.pop(0) if self.server.refusals else 200
        if status == HANGS_UP:
            return
        answer = self.server.content if status == 200 else b"Scan size limit exceeded"
        if status == 200 and (part := self.headers["Range"]):
            first, last = map(int, re.findall(r"\d+", part))
            status, answer = 206, answer[first : last + 1]
        self.send_response(status)
        self.end_headers()
        self.wfile.write(answer)
        self.server.sent += len(answer)

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[Refusing]:
    with Refusing() as running:
        threading.Thread(target=running.serve_forever, args=(0.01,), daemon=True).start()
        yield running
        running.shutdown()


@pytest.mark.parametrize("status", [429, 500, 503, HANGS_UP])
def test_a_busy_server_is_asked_again_after_a_while(server, status):
    server.refusals = [status, status]
    assert get(server.url, pauses=(0, 0)) == b"here it is"


def test_a_server_that_stays_busy_is_not_asked_forever(server):
    server.refusals = [429] * 9
    with pytest.raises(RuntimeError, match="429"):
        get(server.url, pauses=(0, 0))
    assert server.requests == 3


def test_a_refusal_that_will_not_change_is_told_at_once_with_its_reason(server):
    server.refusals = [422]
    with pytest.raises(RuntimeError, match=r"rows.*422.*Scan size limit exceeded"):
        get(server.url, pauses=(0, 0))
    assert server.requests == 1


def test_a_server_that_gives_no_answer_is_an_error_with_its_address(server):
    server.refusals = [HANGS_UP]
    with pytest.raises(RuntimeError, match=r"127\.0\.0\.1"):
        get(server.url, pauses=())


def test_a_part_of_a_file_can_be_fetched(server):
    assert get(server.url, part=range(5, 7)) == b"it"


@pytest.fixture
def archive(server, monkeypatch, tmp_path) -> Refusing:
    """A copy of the set of layouts, whose pictures are noise here."""
    noise, target = random.Random(1), io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as whole:
        for template in range(1, 51):
            for instance in range(3):
                name = f"Template{template}_Instance{instance}"
                picture = noise.randbytes(40_000)
                whole.writestr(f"invoices_dataset_final/images/{name}.jpg", picture)
                whole.writestr(
                    f"invoices_dataset_final/Annotations/Original_Format/{name}.json",
                    json.dumps({"TITLE": {"text": name}}),
                )
    server.content = target.getvalue()
    monkeypatch.setattr(public_dataset, "CACHE", tmp_path)
    monkeypatch.setattr(public_dataset, "ARCHIVE", server.url)
    monkeypatch.setattr(public_dataset, "ARCHIVE_SIZE", len(server.content))
    return server


def test_a_few_pictures_are_taken_out_of_an_archive_without_fetching_all_of_it(archive):
    folder = fetch("layouts", "test", 12)
    lines = (folder / "labels.jsonl").read_text(encoding="utf-8").splitlines()
    listed = [json.loads(line) for line in lines]
    assert [one["label"]["TITLE"]["text"] for one in listed][:3] == [
        "Template2_Instance0",
        "Template2_Instance1",
        "Template4_Instance0",
    ]
    assert [(folder / one["file"]).stat().st_size for one in listed] == [40_000] * 12
    assert archive.sent < len(archive.content) / 2


def test_the_layouts_for_testing_are_not_among_those_for_training(archive):
    seen = {
        split: {file.name.split("_")[0] for file in fetch("layouts", split, count).glob("*.jpg")}
        for split, count in (("train", 40), ("test", 20))
    }
    assert (len(seen["train"]), len(seen["test"])) == (40, 10)
    assert not seen["train"] & seen["test"]


def test_what_was_fetched_before_is_not_fetched_again(archive):
    fetch("layouts", "test", 3)
    before = archive.sent
    fetch("layouts", "test", 4)
    assert archive.sent - before < 2 * public_dataset.AT_ONCE
