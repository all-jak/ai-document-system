"""Used by Alembic, both from the command line and from ``docintel.db.migrate``."""

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.engine import Connection

from docintel.db.models import Base
from docintel.settings import get_settings


def run(connection: Connection) -> None:
    context.configure(
        connection=connection, target_metadata=Base.metadata, compare_server_default=True
    )
    with context.begin_transaction():
        context.run_migrations()


shared = context.config.attributes.get("connection")
if shared is not None:
    run(shared)
else:
    with create_engine(get_settings().database_url).connect() as own:
        run(own)
        own.commit()
