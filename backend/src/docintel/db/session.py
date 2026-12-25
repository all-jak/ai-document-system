"""Connections to PostgreSQL."""

from __future__ import annotations

from sqlalchemy import Engine, ExceptionContext, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from docintel.settings import Settings

_NOTICE_WHEN_GONE = {
    # Both ends ask each other after a minute of silence. Otherwise, a machine that has lost
    # its power could keep its locks for two hours, and nobody could go on with its work.
    "keepalives_idle": 60,
    "keepalives_interval": 10,
    "options": (
        "-c tcp_keepalives_idle=60 -c tcp_keepalives_interval=10"
        " -c idle_in_transaction_session_timeout=10min"
        " -c jit=off"  # Compiling a query takes longer than each of ours. Off from version 19 on.
    ),
}


class Database:
    def __init__(self, url: str, pool_size: int = 10) -> None:
        self.engine: Engine = create_engine(
            url,
            pool_size=pool_size,
            max_overflow=pool_size,
            pool_pre_ping=True,
            hide_parameters=True,  # or errors would carry the text of documents into the log
            connect_args={
                "connect_timeout": 5,
                "application_name": "docintel",
                **_NOTICE_WHEN_GONE,
            },
        )
        event.listen(self.engine, "handle_error", _keep_first_line)
        self.session = sessionmaker(self.engine, class_=Session, expire_on_commit=False)

    @classmethod
    def from_settings(cls, settings: Settings) -> Database:
        return cls(settings.database_url, settings.database_pool)

    def dispose(self) -> None:
        self.engine.dispose()


def _keep_first_line(context: ExceptionContext) -> None:
    """The other lines quote the values that PostgreSQL did not like. Errors go into the log,
    where nothing out of a document belongs."""
    for error in (context.original_exception, context.sqlalchemy_exception):
        if error is not None and error.args:
            error.args = (str(error.args[0]).partition("\n")[0], *error.args[1:])
