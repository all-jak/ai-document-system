import hashlib
import io
import os
import time
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from docintel.pipeline.errors import DocumentError
from docintel.storage import LocalStorage, S3Storage, receive

CONTENT = b"%PDF-1.7 hello" * 1000


@pytest.fixture
def storage(tmp_path):
    return LocalStorage(tmp_path / "files")


def test_an_upload_is_measured_and_hashed_while_it_arrives():
    with receive(io.BytesIO(CONTENT), limit=len(CONTENT)) as incoming:
        assert incoming.size == len(CONTENT)
        assert incoming.sha256 == hashlib.sha256(CONTENT).hexdigest()
        assert incoming.head == CONTENT[:4096]


def test_an_upload_over_the_limit_stops_early():
    class Endless(io.RawIOBase):
        given = 0

        def readinto(self, buffer):
            self.given += len(buffer)
            return len(buffer)

    stream = Endless()
    with pytest.raises(DocumentError) as error, receive(stream, limit=1_000_000):
        pass
    assert error.value.code == "too_large"
    assert stream.given < 5_000_000


def test_a_kept_file_can_be_read_back(storage):
    with receive(io.BytesIO(CONTENT), limit=10**6) as incoming:
        key = storage.keep(incoming, ".pdf")
    with storage.local(key) as path:
        assert path.read_bytes() == CONTENT
        assert path.suffix == ".pdf"
    assert b"".join(storage.read(key)) == CONTENT


def test_a_file_that_is_not_kept_leaves_nothing_behind(storage, tmp_path):
    with receive(io.BytesIO(CONTENT), limit=10**6) as incoming:
        path = incoming.path
        assert path.exists()
    assert not path.exists()


def test_a_full_disk_leaves_no_half_file_behind(storage, tmp_path, monkeypatch):
    def fill_up(source, target):
        Path(target).write_bytes(b"half")
        raise OSError("No space left on device")

    monkeypatch.setattr("docintel.storage.shutil.copyfile", fill_up)
    with pytest.raises(OSError, match="No space"):
        keep(storage, CONTENT)
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []


def test_stored_names_reveal_and_repeat_nothing(storage):
    keys = set()
    for _ in range(3):
        with receive(io.BytesIO(CONTENT), limit=10**6) as incoming:
            keys.add(storage.keep(incoming, ".pdf"))
    assert len(keys) == 3


def test_deleting_twice_is_harmless(storage):
    with receive(io.BytesIO(CONTENT), limit=10**6) as incoming:
        key = storage.keep(incoming, ".pdf")
    storage.delete(key)
    storage.delete(key)
    with pytest.raises(DocumentError) as error, storage.local(key):
        pass
    assert error.value.code == "file_missing"


@pytest.mark.parametrize(
    "key",
    [
        "../secret.txt",
        "ab/../../secret.txt",
        "/etc/passwd",
        # Elsewhere "C:" is an ordinary folder name, which stays inside.
        pytest.param("C:/x", marks=pytest.mark.skipif(os.name != "nt", reason="needs drives")),
    ],
)
def test_keys_cannot_leave_the_storage_folder(storage, tmp_path, key):
    (tmp_path / "secret.txt").write_text("secret")
    with pytest.raises(ValueError, match="key"), storage.local(key):
        pass


class Bucket:
    """The few S3 calls that are used, kept in memory."""

    def __init__(self):
        self.objects = {}
        self.downloads = 0

    def upload_file(self, Filename, Bucket, Key, ExtraArgs=None):
        self.objects[Key] = Path(Filename).read_bytes()

    def download_file(self, Bucket, Key, Filename):
        self.downloads += 1
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        Path(Filename).write_bytes(self.objects[Key])

    def delete_object(self, *, Bucket, Key):
        self.objects.pop(Key, None)


def keep(storage, content):
    with receive(io.BytesIO(content), limit=10**6) as incoming:
        return storage.keep(incoming, ".pdf")


def test_a_bucket_file_is_downloaded_once_and_then_read_from_disk(tmp_path):
    bucket = Bucket()
    storage = S3Storage(bucket, "files", tmp_path / "cache")
    key = keep(storage, CONTENT)
    for _ in range(3):
        with storage.local(key) as path:
            assert path.read_bytes() == CONTENT
    assert bucket.downloads == 1
    storage.delete(key)
    with pytest.raises(DocumentError) as error, storage.local(key):
        pass
    assert error.value.code == "file_missing"


def test_the_disk_copies_of_bucket_files_do_not_grow_without_limit(tmp_path):
    storage = S3Storage(Bucket(), "files", tmp_path / "cache", cache_bytes=2500)
    keys = [keep(storage, bytes([n]) * 1000) for n in range(5)]
    for n, key in enumerate(keys):
        with storage.local(key) as path:
            assert path.read_bytes() == bytes([n]) * 1000
    kept = sum(path.stat().st_size for path in (tmp_path / "cache").rglob("*") if path.is_file())
    assert kept <= 2500


def test_a_download_that_breaks_off_leaves_nothing_behind(tmp_path):
    class Interrupted(Bucket):
        def download_file(self, Bucket, Key, Filename):
            Path(Filename).write_bytes(b"half")
            raise ConnectionError("the network is gone")

    storage = S3Storage(Interrupted(), "files", tmp_path / "cache")
    with pytest.raises(ConnectionError), storage.local(keep(storage, CONTENT)):
        pass
    assert [path for path in (tmp_path / "cache").rglob("*") if path.is_file()] == []


def test_a_disk_copy_that_another_process_removes_is_downloaded_again(tmp_path, monkeypatch):
    bucket = Bucket()
    storage = S3Storage(bucket, "files", tmp_path / "cache")
    key = keep(storage, CONTENT)
    with storage.local(key) as path:
        path.unlink()
    # It was still there a moment ago.
    monkeypatch.setattr(Path, "is_file", lambda path: True)
    with storage.local(key) as path:
        assert path.read_bytes() == CONTENT


def test_what_an_ended_process_left_half_downloaded_makes_room_too(tmp_path):
    left = tmp_path / "cache" / "ab" / "abc.pdf.123.partial"
    left.parent.mkdir(parents=True)
    left.write_bytes(bytes(2000))
    yesterday = time.time() - 86_400
    os.utime(left, (yesterday, yesterday))
    storage = S3Storage(Bucket(), "files", tmp_path / "cache", cache_bytes=2500)
    with storage.local(keep(storage, bytes(1000))) as path:
        assert path.is_file()
    assert not left.exists()
