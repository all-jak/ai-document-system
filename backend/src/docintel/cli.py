"""Looking after an installation: ``docintel --help`` lists what can be done.

Accounts are only made here, so there is no page on which a stranger could try to make one.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from getpass import getpass
from uuid import UUID

from docintel.db.session import Database
from docintel.db.types import JobKind, Role
from docintel.services import accounts
from docintel.services.errors import Conflict, ServiceError
from docintel.settings import Settings

NEW_PASSWORD = "DOCINTEL_NEW_PASSWORD"  # noqa: S105 - the name of a variable


class Mistake(Exception):
    """Something the person at the keyboard can put right."""


def main(arguments: Sequence[str] | None = None) -> int:
    chosen = _parser().parse_args(arguments)
    try:
        chosen.run(chosen, Settings())
    except (Mistake, ServiceError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="docintel", description=__doc__)
    commands = parser.add_subparsers(required=True, metavar="command")
    roles = [role.value for role in Role]

    def add(name: str, run: Callable, about: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=about, description=about)
        command.set_defaults(run=run)
        return command

    migrate = add("migrate", _migrate, "Create the database tables, or bring them up to date.")
    migrate.add_argument(
        "--back-to",
        metavar="VERSION",
        help="go back to an earlier version, for example 0001. What later ones added is lost",
    )

    create = add("create-user", _create_user, "Make an account for a person.")
    create.add_argument("email")
    create.add_argument("--name", required=True)
    create.add_argument("--role", choices=roles, default=Role.REVIEWER.value)
    create.add_argument(
        "--if-missing", action="store_true", help="do nothing if there already is an account"
    )
    password = add("set-password", _set_password, "Give a person a new password.")
    password.add_argument("email")
    deactivate = add("deactivate-user", _deactivate, "Sign a person out and keep them out.")
    deactivate.add_argument("email")

    key = add("create-key", _create_key, "Make a key for another system. It is shown only once.")
    key.add_argument("name", help="which system it is for")
    key.add_argument("--role", choices=roles, default=Role.REVIEWER.value)
    revoke = add("revoke-key", _revoke_key, "Make a key worthless.")
    revoke.add_argument("prefix", help="the first characters, as shown when it was made")

    add("fetch-models", _fetch_models, "Download the models, so that no page has to wait for it.")
    add("openapi", _openapi, "Print the description of the HTTP API.")
    return parser


# --- Commands --------------------------------------------------------------------


def _migrate(chosen: argparse.Namespace, settings: Settings) -> None:
    from alembic.util import CommandError

    from docintel.db.migrate import downgrade, upgrade

    if chosen.back_to is None:
        upgrade(settings.database_url)
        print("The database is up to date.")
        return
    try:
        downgrade(settings.database_url, chosen.back_to)
    except CommandError as error:
        raise Mistake(f"There is no version {chosen.back_to} to go back to.") from error
    print(f"The database is back at version {chosen.back_to}.")


def _create_user(chosen: argparse.Namespace, settings: Settings) -> None:
    password, role = _password(), Role(chosen.role)
    try:
        with _database(settings) as database:
            accounts.create_user(database, chosen.email, chosen.name, password, role)
    except Conflict:
        if not chosen.if_missing:
            raise
        print(f"{chosen.email} already has an account.")
    else:
        print(f"{chosen.email} can sign in now, with the role {role}.")


def _set_password(chosen: argparse.Namespace, settings: Settings) -> None:
    password = _password()
    with _database(settings) as database:
        accounts.set_password(database, chosen.email, password)
    print(f"The password of {chosen.email} was changed, and all sessions have ended.")


def _deactivate(chosen: argparse.Namespace, settings: Settings) -> None:
    with _database(settings) as database:
        accounts.deactivate(database, chosen.email)
    print(f"{chosen.email} can't sign in any more.")


def _create_key(chosen: argparse.Namespace, settings: Settings) -> None:
    with _database(settings) as database:
        key = accounts.create_key(database, chosen.name, Role(chosen.role))
    print(f"Key for {chosen.name}. Keep it somewhere safe, it can't be shown again:")
    print(key)


def _revoke_key(chosen: argparse.Namespace, settings: Settings) -> None:
    with _database(settings) as database:
        accounts.revoke_key(database, chosen.prefix)
    print(f"The key {chosen.prefix}… no longer works.")


def _fetch_models(_: argparse.Namespace, settings: Settings) -> None:
    from docintel.pipeline.ocr import warm_up
    from docintel.services.embedding import LocalEmbedder

    warm_up(settings.ocr_threads)
    LocalEmbedder(settings.embedding_model, settings.model_dir).embed(["ready"])
    print("The models are here.")


def _openapi(_: argparse.Namespace, settings: Settings) -> None:
    from docintel.api.app import create_app
    from docintel.runtime import Runtime

    description = create_app(Runtime(settings, queue=_Nowhere(), live=_Nowhere())).openapi()
    json.dump(description, sys.stdout, indent=2)
    print()


class _Nowhere:
    """Stands in for the queue when nothing is going to be processed."""

    def send(self, job_id: UUID, kind: JobKind, priority: int, delay: float) -> None: ...

    def is_empty(self, kind: JobKind) -> bool:
        return True

    def publish(self, message: dict) -> None: ...


@contextmanager
def _database(settings: Settings) -> Generator[Database]:
    database = Database.from_settings(settings)
    try:
        yield database
    finally:
        database.dispose()


def _password() -> str:
    if given := os.environ.get(NEW_PASSWORD):
        return given
    password = getpass("New password: ")
    if getpass("The same again: ") != password:
        raise Mistake("The two passwords are not the same.")
    return password


if __name__ == "__main__":
    raise SystemExit(main())
