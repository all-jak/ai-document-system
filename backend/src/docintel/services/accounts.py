"""Who may use the system: people with a password, and other systems with a key."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docintel.db.models import ApiKey, User, UserSession
from docintel.db.session import Database
from docintel.db.types import Role
from docintel.security import hash_password, hash_token, new_token, verify_password
from docintel.services.errors import Conflict, Invalid, NotFound

KEY_PREFIX = "dk_"
SHOWN_OF_KEY = 11
SHORTEST_PASSWORD = 12
LONGEST_PASSWORD = 200
_EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s.]+(\.[^@\s.]+)+")


@dataclass(frozen=True, slots=True)
class Identity:
    """Who sent a request. ``user_id`` is empty for a key."""

    name: str
    role: Role
    user_id: UUID | None = None
    email: str | None = None
    key_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class SignedIn:
    token: str
    expires_at: datetime
    identity: Identity


# --- People --------------------------------------------------------------------


def create_user(database: Database, email: str, name: str, password: str, role: Role) -> UUID:
    email, name = email.strip(), " ".join(name.split())
    if not _EMAIL.fullmatch(email):
        raise Invalid("invalid_email", "This is not an email address.", "email")
    if not name:
        raise Invalid("invalid_name", "Give the person a name.", "name")
    user = User(email=email, name=name, role=role, password_hash=_hashed(password))
    try:
        with database.session() as session, session.begin():
            session.add(user)
    except IntegrityError:
        raise Conflict("email_taken", "There is already an account with this address.") from None
    return user.id


def set_password(database: Database, email: str, password: str) -> None:
    """Changing a password signs the person out everywhere."""
    hashed = _hashed(password)
    with database.session() as session, session.begin():
        user = _user(session, email)
        user.password_hash = hashed
        _end_sessions(session, user)


def deactivate(database: Database, email: str) -> None:
    with database.session() as session, session.begin():
        user = _user(session, email)
        user.active = False
        _end_sessions(session, user)


def _user(session: Session, email: str) -> User:
    user = session.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))
    if user is None:
        raise NotFound("user_not_found", "There is no account with this address.")
    return user


def _end_sessions(session: Session, user: User) -> None:
    session.execute(delete(UserSession).where(UserSession.user_id == user.id))


def _hashed(password: str) -> str:
    if not SHORTEST_PASSWORD <= len(password) <= LONGEST_PASSWORD:
        raise Invalid(
            "invalid_password",
            f"Use a password with {SHORTEST_PASSWORD} to {LONGEST_PASSWORD} characters.",
            "password",
        )
    return hash_password(password)


# --- Sessions ------------------------------------------------------------------


def sign_in(database: Database, email: str, password: str, *, hours: int) -> SignedIn | None:
    """Without a reason for a refusal, which would tell a stranger who has an account."""
    with database.session() as session:
        user = session.scalar(
            select(User).where(func.lower(User.email) == email.strip().lower(), User.active)
        )
    known = verify_password(password[: LONGEST_PASSWORD + 1], user.password_hash if user else None)
    if user is None or not known:
        return None
    token, hashed = new_token()
    with database.session() as session, session.begin():
        now = session.scalars(select(func.now())).one()
        session.execute(delete(UserSession).where(UserSession.expires_at < now))
        expires_at = now + timedelta(hours=hours)
        session.add(UserSession(token_hash=hashed, user_id=user.id, expires_at=expires_at))
    return SignedIn(token, expires_at, _identity(user))


def sign_out(database: Database, token: str) -> None:
    with database.session() as session, session.begin():
        session.execute(delete(UserSession).where(UserSession.token_hash == hash_token(token)))


def by_session(database: Database, token: str) -> Identity | None:
    with database.session() as session:
        user = session.scalar(
            select(User)
            .join(UserSession, UserSession.user_id == User.id)
            .where(
                UserSession.token_hash == hash_token(token),
                UserSession.expires_at > func.now(),
                User.active,
            )
        )
    return _identity(user) if user else None


def _identity(user: User) -> Identity:
    return Identity(user.name, user.role, user_id=user.id, email=user.email)


# --- Keys ----------------------------------------------------------------------


def create_key(database: Database, name: str, role: Role) -> str:
    """The key is returned once and can't be shown again."""
    key, hashed = new_token(KEY_PREFIX)
    with database.session() as session, session.begin():
        session.add(ApiKey(name=name, prefix=key[:SHOWN_OF_KEY], key_hash=hashed, role=role))
    return key


def revoke_key(database: Database, prefix: str) -> None:
    with database.session() as session, session.begin():
        revoked = session.scalars(
            update(ApiKey)
            .where(ApiKey.prefix == prefix, ApiKey.revoked_at.is_(None))
            .values(revoked_at=func.now())
            .returning(ApiKey.id)
        ).all()
        if not revoked:
            raise NotFound("key_not_found", "There is no active key that starts like this.")


def by_key(database: Database, key: str) -> Identity | None:
    with database.session() as session, session.begin():
        found = session.scalar(
            select(ApiKey).where(ApiKey.key_hash == hash_token(key), ApiKey.revoked_at.is_(None))
        )
        if found is None:
            return None
        # Once a minute is exact enough, and saves a write with every request.
        not_lately = or_(
            ApiKey.last_used_at.is_(None),
            ApiKey.last_used_at < func.now() - timedelta(minutes=1),
        )
        session.execute(
            update(ApiKey)
            .where(ApiKey.id == found.id, not_lately)
            .values(last_used_at=func.now())
            .execution_options(synchronize_session=False)
        )
        return Identity(found.name, found.role, key_id=found.id)
