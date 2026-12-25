"""Passwords and tokens. Neither is ever stored in a readable form."""

from __future__ import annotations

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()  # Argon2id with the RFC 9106 low-memory parameters
_NOBODY = _hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, stored: str | None) -> bool:
    """Checks against a throwaway hash when there is no account, so that the time
    taken does not reveal which email addresses exist."""
    try:
        return _hasher.verify(stored or _NOBODY, password) and stored is not None
    except VerificationError, InvalidHashError:
        return False


def new_token(prefix: str = "") -> tuple[str, str]:
    """A random token and the hash to store in its place."""
    token = prefix + secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    # A fast hash is enough here: the token has 256 random bits and can't be guessed.
    return hashlib.sha256(token.encode()).hexdigest()
