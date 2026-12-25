import json

import pytest
from sqlalchemy import create_engine, inspect

from docintel.cli import main
from docintel.db.types import Role
from docintel.services import accounts

pytestmark = pytest.mark.services

PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def configured(monkeypatch, database_url, database):
    monkeypatch.setenv("DOCINTEL_DATABASE_URL", database_url)
    monkeypatch.setenv("DOCINTEL_REDIS_URL", "redis://127.0.0.1:1/0")


@pytest.fixture
def typed(monkeypatch):
    """What a person types when asked for a password."""
    answers: list[str] = []
    monkeypatch.setattr("docintel.cli.getpass", lambda _: answers.pop(0))
    return answers


def tables(address):
    engine = create_engine(address)
    names = set(inspect(engine).get_table_names())
    engine.dispose()
    return names


def signed_in(database, email):
    return accounts.sign_in(database, email, PASSWORD, hours=1)


def test_the_first_account_is_made_on_the_command_line(database, typed, capsys):
    typed += [PASSWORD, PASSWORD]
    assert main(["create-user", "ana@example.com", "--name", "Ana", "--role", "admin"]) == 0
    assert "ana@example.com" in capsys.readouterr().out
    assert signed_in(database, "ana@example.com").identity.role is Role.ADMIN


def test_a_password_typed_differently_the_second_time_is_not_used(database, typed, capsys):
    typed += [PASSWORD, "correct horse"]
    assert main(["create-user", "ana@example.com", "--name", "Ana"]) == 1
    assert "not the same" in capsys.readouterr().err
    assert signed_in(database, "ana@example.com") is None


def test_scripts_give_the_password_in_the_environment(database, monkeypatch, capsys):
    monkeypatch.setenv("DOCINTEL_NEW_PASSWORD", PASSWORD)
    assert main(["create-user", "ana@example.com", "--name", "Ana"]) == 0
    assert signed_in(database, "ana@example.com").identity.role is Role.REVIEWER
    again = ["create-user", "ana@example.com", "--name", "Ana"]
    assert main(again) == 1
    assert "already an account" in capsys.readouterr().err
    assert main([*again, "--if-missing"]) == 0


def test_a_forgotten_password_can_be_replaced(database, typed):
    accounts.create_user(database, "ana@example.com", "Ana", "another password", Role.VIEWER)
    typed += [PASSWORD, PASSWORD]
    assert main(["set-password", "ana@example.com"]) == 0
    assert signed_in(database, "ana@example.com")


def test_someone_who_leaves_loses_access(database, capsys):
    accounts.create_user(database, "ana@example.com", "Ana", PASSWORD, Role.VIEWER)
    assert main(["deactivate-user", "ana@example.com"]) == 0
    assert signed_in(database, "ana@example.com") is None
    assert main(["deactivate-user", "ben@example.com"]) == 1
    assert "no account" in capsys.readouterr().err


def test_a_key_is_shown_once_and_can_be_revoked(database, capsys):
    assert main(["create-key", "ERP import", "--role", "viewer"]) == 0
    key = capsys.readouterr().out.strip().splitlines()[-1]
    assert accounts.by_key(database, key).role is Role.VIEWER
    assert main(["revoke-key", key[:11]]) == 0
    assert accounts.by_key(database, key) is None


def test_the_database_is_created_by_migrating(empty_database_url, monkeypatch, capsys):
    monkeypatch.setenv("DOCINTEL_DATABASE_URL", empty_database_url)
    assert main(["migrate"]) == 0
    assert "documents" in tables(empty_database_url)


def test_a_new_version_that_does_not_work_out_can_be_taken_back(
    empty_database_url, monkeypatch, capsys
):
    monkeypatch.setenv("DOCINTEL_DATABASE_URL", empty_database_url)
    main(["migrate"])
    assert main(["migrate", "--back-to", "0099"]) == 1
    assert "0099" in capsys.readouterr().err
    assert main(["migrate", "--back-to", "0001"]) == 0
    assert "0001" in capsys.readouterr().out
    assert "documents" in tables(empty_database_url)
    assert main(["migrate", "--back-to", "base"]) == 0
    assert tables(empty_database_url) == {"alembic_version"}


def test_the_api_can_be_described_without_any_server(monkeypatch, capsys):
    monkeypatch.setenv("DOCINTEL_DATABASE_URL", "postgresql+psycopg://nobody@127.0.0.1:1/none")
    assert main(["openapi"]) == 0
    description = json.loads(capsys.readouterr().out)
    assert "/v1/documents" in description["paths"]
