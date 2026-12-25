from datetime import timedelta

import pytest
from sqlalchemy import select, update

from docintel.db.models import ApiKey, User, UserSession
from docintel.db.types import Role
from docintel.security import hash_token
from docintel.services import accounts
from docintel.services.errors import Conflict, Invalid, NotFound

pytestmark = pytest.mark.services

PASSWORD = "correct horse battery"


@pytest.fixture
def ana(database):
    return accounts.create_user(database, "Ana@Example.com ", "Ana Lima", PASSWORD, Role.REVIEWER)


class TestUsers:
    def test_a_user_can_sign_in_whatever_the_case_of_the_address(self, database, ana):
        signed_in = accounts.sign_in(database, "ana@example.COM", PASSWORD, hours=1)
        assert signed_in.identity.user_id == ana
        assert signed_in.identity.name == "Ana Lima"
        assert signed_in.identity.role is Role.REVIEWER

    def test_a_wrong_password_and_an_unknown_address_get_the_same_answer(self, database, ana):
        assert accounts.sign_in(database, "ana@example.com", "wrong", hours=1) is None
        assert accounts.sign_in(database, "nobody@example.com", PASSWORD, hours=1) is None

    def test_an_address_can_only_be_used_once(self, database, ana):
        with pytest.raises(Conflict):
            accounts.create_user(database, "ANA@example.com", "Other", PASSWORD, Role.VIEWER)

    @pytest.mark.parametrize(
        ("email", "name", "password"),
        [("no-address", "Ana", PASSWORD), ("a@b.c", " ", PASSWORD), ("a@b.c", "Ana", "short")],
    )
    def test_incomplete_accounts_are_refused(self, database, email, name, password):
        with pytest.raises(Invalid):
            accounts.create_user(database, email, name, password, Role.VIEWER)

    def test_a_deactivated_user_is_signed_out(self, database, ana):
        token = accounts.sign_in(database, "ana@example.com", PASSWORD, hours=1).token
        accounts.deactivate(database, "ana@example.com")
        assert accounts.by_session(database, token) is None
        assert accounts.sign_in(database, "ana@example.com", PASSWORD, hours=1) is None

    def test_a_new_password_ends_all_sessions(self, database, ana):
        token = accounts.sign_in(database, "ana@example.com", PASSWORD, hours=1).token
        accounts.set_password(database, "ana@example.com", "another long password")
        assert accounts.by_session(database, token) is None
        assert accounts.sign_in(database, "ana@example.com", "another long password", hours=1)
        with pytest.raises(NotFound):
            accounts.set_password(database, "nobody@example.com", "another long password")


class TestSessions:
    def test_a_token_identifies_its_user_until_it_is_signed_out(self, database, ana):
        token = accounts.sign_in(database, "ana@example.com", PASSWORD, hours=1).token
        assert accounts.by_session(database, token).user_id == ana
        accounts.sign_out(database, token)
        assert accounts.by_session(database, token) is None
        assert accounts.by_session(database, "made up") is None

    def test_an_expired_session_is_worth_nothing(self, database, ana):
        token = accounts.sign_in(database, "ana@example.com", PASSWORD, hours=1).token
        with database.session() as session, session.begin():
            earlier = UserSession.expires_at - timedelta(hours=2)
            session.execute(update(UserSession).values(expires_at=earlier))
        assert accounts.by_session(database, token) is None

    def test_signing_in_clears_out_expired_sessions(self, database, ana):
        accounts.sign_in(database, "ana@example.com", PASSWORD, hours=1)
        with database.session() as session, session.begin():
            earlier = UserSession.expires_at - timedelta(hours=2)
            session.execute(update(UserSession).values(expires_at=earlier))
        accounts.sign_in(database, "ana@example.com", PASSWORD, hours=1)
        with database.session() as session:
            assert len(session.scalars(select(UserSession)).all()) == 1

    def test_only_a_hash_of_the_token_is_stored(self, database, ana):
        token = accounts.sign_in(database, "ana@example.com", PASSWORD, hours=1).token
        with database.session() as session:
            [stored] = session.scalars(select(UserSession))
        assert stored.token_hash == hash_token(token)


class TestApiKeys:
    def test_a_key_identifies_a_system_with_a_role(self, database):
        key = accounts.create_key(database, "ERP import", Role.REVIEWER)
        identity = accounts.by_key(database, key)
        assert (identity.name, identity.role, identity.user_id) == (
            "ERP import",
            Role.REVIEWER,
            None,
        )
        assert accounts.by_key(database, "dk_made-up") is None

    def test_a_revoked_key_is_refused(self, database):
        key = accounts.create_key(database, "ERP import", Role.VIEWER)
        with database.session() as session:
            [stored] = session.scalars(select(ApiKey))
        assert key.startswith(stored.prefix)
        assert key not in (stored.key_hash, stored.prefix)
        accounts.revoke_key(database, stored.prefix)
        assert accounts.by_key(database, key) is None
        with pytest.raises(NotFound):
            accounts.revoke_key(database, "dk_nothing")

    def test_the_last_use_is_noted(self, database):
        key = accounts.create_key(database, "ERP import", Role.VIEWER)
        accounts.by_key(database, key)
        with database.session() as session:
            [stored] = session.scalars(select(ApiKey))
        assert stored.last_used_at is not None


def test_passwords_are_not_stored(database, ana):
    with database.session() as session:
        [user] = session.scalars(select(User))
    assert PASSWORD not in user.password_hash
    assert user.email == "Ana@Example.com"
