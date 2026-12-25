"""Bringing a database up to date, or back, from Python and without an alembic.ini."""

from __future__ import annotations

from collections.abc import Callable

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

_LOCK = 7_204_118
"""Any constant will do. It keeps two starting containers from migrating at once."""


def upgrade(database_url: str) -> None:
    _go(command.upgrade, database_url, "head")


def downgrade(database_url: str, revision: str) -> None:
    """Go back to an earlier version. What later ones have added is lost."""
    _go(command.downgrade, database_url, revision)


def _go(way: Callable[[Config, str], None], database_url: str, revision: str) -> None:
    config = Config()
    config.set_main_option("script_location", "docintel:db/migrations")
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK})
            config.attributes["connection"] = connection
            way(config, revision)
    finally:
        engine.dispose()
