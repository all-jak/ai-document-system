"""Fixtures that start or connect to PostgreSQL and Redis."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
import redis
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from docintel.db.migrate import upgrade
from docintel.db.models import Base
from docintel.db.session import Database
from docintel.settings import Settings

__all__ = [
    "clean_state",
    "database",
    "database_url",
    "empty_database_url",
    "redis_url",
    "session",
    "settings",
]

REPOSITORY = Path(__file__).resolve().parents[3]


def _embedded_server() -> str:
    import pixeltable_pgserver

    data = REPOSITORY / ".local" / "test-postgres"
    data.parent.mkdir(exist_ok=True)
    return pixeltable_pgserver.get_server(data).get_uri()


@contextmanager
def _new_database():
    server = os.environ.get("DOCINTEL_TEST_DATABASE_URL") or _embedded_server()
    address = make_url(server).set(drivername="postgresql+psycopg")
    name = f"test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(address, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    try:
        yield address.set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()


@pytest.fixture(scope="session")
def database_url():
    """A migrated database of its own for this test process."""
    with _new_database() as url:
        upgrade(url)
        yield url


@pytest.fixture
def empty_database_url():
    """A database without any tables, for a single test."""
    with _new_database() as url:
        yield url


def _redis_program() -> str | None:
    bundled = next((REPOSITORY / ".local" / "redis").rglob("redis-server.exe"), None)
    return shutil.which("redis-server") or (str(bundled) if bundled else None)


@pytest.fixture(scope="session")
def redis_url(tmp_path_factory):
    given = os.environ.get("DOCINTEL_TEST_REDIS_URL")
    if given:
        yield given
        return
    program = _redis_program()
    if program is None:
        pytest.skip("needs redis-server or DOCINTEL_TEST_REDIS_URL")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    process = subprocess.Popen(
        [program, "--port", str(port), "--bind", "127.0.0.1", "--save", ""],
        cwd=tmp_path_factory.mktemp("redis"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"redis://127.0.0.1:{port}/0"
    client = redis.Redis.from_url(url)
    for _ in range(100):
        try:
            client.ping()
            break
        except redis.ConnectionError:
            time.sleep(0.05)
    client.close()
    yield url
    process.terminate()
    process.wait(10)


def new_settings(database_url, folder) -> Settings:
    return Settings(
        database_url=database_url,
        redis_url="redis://127.0.0.1:1/0",
        storage_dir=folder / "files",
        _env_file=None,
    )


@pytest.fixture
def settings(database_url, tmp_path):
    return new_settings(database_url, tmp_path)


@pytest.fixture(scope="session")
def database(database_url):
    database = Database(database_url)
    yield database
    database.dispose()


def empty(database) -> None:
    """With the few rows of a test, DELETE is thirty times faster than TRUNCATE."""
    with database.session() as session:
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(table.delete())
        session.commit()


@pytest.fixture(autouse=True)
def clean_state(request):
    """Empty every table after a test that used the database.

    Tests marked ``shared_data`` only read, and share what a fixture of their class put in.
    """
    yield
    if "database" in request.fixturenames and not request.node.get_closest_marker("shared_data"):
        empty(request.getfixturevalue("database"))
    if "redis_url" in request.fixturenames:
        with redis.Redis.from_url(request.getfixturevalue("redis_url")) as client:
            client.flushdb()


@pytest.fixture
def session(database):
    with database.session() as session:
        yield session
