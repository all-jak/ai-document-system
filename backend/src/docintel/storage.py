"""Where uploaded files live: a folder on disk, or an S3 bucket.

Files are stored under random names. The name a person gave a file is kept in the
database only and never becomes part of a path.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import tempfile
import time
import uuid
from collections.abc import Generator, Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Protocol

from docintel.pipeline.errors import DocumentError
from docintel.pipeline.files import HEAD_BYTES
from docintel.settings import Settings

_BLOCK = 1024 * 1024
_LONGEST_DOWNLOAD = 3600
"""Seconds after which a file that is only half there belongs to a process that has ended."""


@dataclass(frozen=True)
class Incoming:
    """An upload that has arrived but has not been kept yet."""

    path: Path
    size: int
    sha256: str
    head: bytes


@contextmanager
def receive(stream: BinaryIO, limit: int) -> Generator[Incoming]:
    """Copy an upload to a temporary file, which is removed afterwards."""
    with tempfile.TemporaryDirectory(prefix="docintel-") as folder:
        path = Path(folder) / "upload"
        digest = hashlib.sha256()
        size = 0
        head = b""
        with path.open("wb") as target:
            while block := stream.read(_BLOCK):
                size += len(block)
                if size > limit:
                    raise DocumentError(
                        "too_large", f"The file is larger than {limit // 1024 // 1024} MB."
                    )
                if len(head) < HEAD_BYTES:
                    head = (head + block)[:HEAD_BYTES]
                digest.update(block)
                target.write(block)
        yield Incoming(path, size, digest.hexdigest(), head)


def _new_key(extension: str) -> str:
    name = uuid.uuid4().hex
    return f"{name[:2]}/{name}{extension}"


def _missing() -> DocumentError:
    return DocumentError("file_missing", "The original file is no longer stored.")


@contextmanager
def _whole_or_not_at_all(partial: Path) -> Generator[None]:
    """Remove a file that is only half written if the rest can't follow."""
    try:
        yield
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


class Storage(Protocol):
    def keep(self, incoming: Incoming, extension: str) -> str:
        """Store an upload for good and return its key."""
        ...

    def local(self, key: str) -> AbstractContextManager[Path]:
        """The file as a path, for readers that need one."""
        ...

    def read(self, key: str) -> Iterator[bytes]: ...

    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        path = (self._root / key).resolve()
        if not path.is_relative_to(self._root):
            raise ValueError("The key points outside the storage folder.")
        return path

    def keep(self, incoming: Incoming, extension: str) -> str:
        key = _new_key(extension)
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Copy next to the final place first: a crash never leaves half a file there.
        partial = path.with_name(f"{path.name}.partial")
        with _whole_or_not_at_all(partial):
            shutil.copyfile(incoming.path, partial)
            partial.replace(path)
        return key

    @contextmanager
    def local(self, key: str) -> Generator[Path]:
        path = self._path(key)
        if not path.is_file():
            raise _missing()
        yield path

    def read(self, key: str) -> Iterator[bytes]:
        with self.local(key) as path, path.open("rb") as file:
            while block := file.read(_BLOCK):
                yield block

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class S3Client(Protocol):
    """The part of the boto3 client that is used here."""

    def upload_file(self, Filename: str, Bucket: str, Key: str, ExtraArgs: Any = None) -> Any: ...

    def download_file(self, Bucket: str, Key: str, Filename: str) -> Any: ...

    def delete_object(self, *, Bucket: str, Key: str) -> Any: ...


class S3Storage:
    """Keeps recently used files on local disk, because one document is read many times."""

    def __init__(
        self, client: S3Client, bucket: str, cache: Path, cache_bytes: int = 2 * 1024**3
    ) -> None:
        self._client = client
        self._bucket = bucket
        self._cache = LocalStorage(cache)
        self._cache_root = cache
        self._cache_bytes = cache_bytes

    def keep(self, incoming: Incoming, extension: str) -> str:
        key = _new_key(extension)
        self._client.upload_file(
            str(incoming.path),
            self._bucket,
            key,
            ExtraArgs={"ServerSideEncryption": "AES256"},
        )
        return key

    @contextmanager
    def local(self, key: str) -> Generator[Path]:
        path = self._cache._path(key)
        try:
            os.utime(path)  # what was used last is kept longest
        except FileNotFoundError:
            self._download(key, path)
        yield path

    def _download(self, key: str, path: Path) -> None:
        from botocore.exceptions import ClientError

        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(f"{path.name}.{uuid.uuid4().hex}.partial")
        with _whole_or_not_at_all(partial):
            try:
                self._client.download_file(self._bucket, key, str(partial))
            except ClientError as error:
                if error.response.get("Error", {}).get("Code") in ("404", "NoSuchKey"):
                    raise _missing() from error
                raise
            self._make_room()
            partial.replace(path)

    def _make_room(self) -> None:
        copies = sorted(self._copies())
        size = sum(copy[1] for copy in copies)
        for used_at, bytes_, path in copies:
            if size <= self._cache_bytes:
                break
            if path.suffix == ".partial" and used_at > time.time() - _LONGEST_DOWNLOAD:
                continue
            path.unlink(missing_ok=True)
            size -= bytes_

    def _copies(self) -> Iterator[tuple[float, int, Path]]:
        """When each file on the local disk was last used, and how large it is."""
        for path in self._cache_root.rglob("*"):
            with suppress(FileNotFoundError):  # other processes make room as well
                status = path.stat()
                if stat.S_ISREG(status.st_mode):
                    yield status.st_mtime, status.st_size, path

    def read(self, key: str) -> Iterator[bytes]:
        with self.local(key) as path, path.open("rb") as file:
            while block := file.read(_BLOCK):
                yield block

    def delete(self, key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=key)
        self._cache.delete(key)


def open_storage(settings: Settings) -> Storage:
    if settings.s3_bucket is None:
        return LocalStorage(settings.storage_dir)
    import boto3

    access, secret = settings.s3_access_key, settings.s3_secret_key
    client = boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        region_name=settings.s3_region,
        aws_access_key_id=access.get_secret_value() if access else None,
        aws_secret_access_key=secret.get_secret_value() if secret else None,
    )
    return S3Storage(client, settings.s3_bucket, settings.storage_dir / "cache")
