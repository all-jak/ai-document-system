"""Who is asking, and what they may do."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request, Response, Security
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer

from docintel.api.limits import Limiter
from docintel.api.problems import Refusal
from docintel.db.types import Role
from docintel.runtime import Runtime
from docintel.services import accounts
from docintel.services.accounts import Identity, SignedIn
from docintel.settings import Settings

_SAFE = ("GET", "HEAD", "OPTIONS")
_RANKS = (Role.VIEWER, Role.REVIEWER, Role.ADMIN)
_PER_ADDRESS = 10
"""Attempts to sign in from one address, as a multiple of those for one account."""

_by_cookie = APIKeyCookie(
    name="docintel_session", auto_error=False, description="Set by signing in."
)
_by_key = HTTPBearer(auto_error=False, description="A key for another system.")


def runtime(request: Request) -> Runtime:
    return request.app.state.runtime


def limiter(request: Request) -> Limiter:
    return request.app.state.limiter


Work = Annotated[Runtime, Depends(runtime)]
Limits = Annotated[Limiter, Depends(limiter)]


# --- The session cookie ----------------------------------------------------------


def _cookie_name(settings: Settings) -> str:
    """Browsers only accept the prefix on a secure cookie that no subdomain can set."""
    return "__Host-docintel_session" if settings.is_production else "docintel_session"


def session_token(request: Request, settings: Settings) -> str | None:
    return request.cookies.get(_cookie_name(settings))


def give_cookie(response: Response, signed_in: SignedIn, settings: Settings) -> None:
    response.set_cookie(
        _cookie_name(settings),
        signed_in.token,
        max_age=settings.session_hours * 3600,
        path="/",
        secure=settings.is_production,
        httponly=True,
        samesite="lax",
    )


def take_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        _cookie_name(settings), path="/", secure=settings.is_production, httponly=True
    )


def check_origin(request: Request, settings: Settings, *, required: bool = True) -> None:
    """A browser sends the cookie along with requests that other sites make."""
    origin = request.headers.get("origin")
    if origin in settings.web_origins or (origin is None and not required):
        return
    raise Refusal(403, "wrong_origin", "This request did not come from the web app.")


# --- Every request ---------------------------------------------------------------


def remember_caller(request: Request, person: Identity) -> None:
    """For the log, so that it can be found out who deleted something, or with which key."""
    request.state.caller = (
        {"user": str(person.user_id)} if person.user_id else {"key": str(person.key_id)}
    )


def identity(
    request: Request,
    work: Work,
    limits: Limits,
    _cookie: Annotated[str | None, Security(_by_cookie)],
    key: Annotated[HTTPAuthorizationCredentials | None, Security(_by_key)],
) -> Identity:
    settings = work.settings
    if key:
        person = accounts.by_key(work.database, key.credentials)
    elif token := session_token(request, settings):
        person = accounts.by_session(work.database, token)
    else:
        person = None
    if person is None:
        detail = "Sign in, or send a valid key."
        raise Refusal(401, "not_signed_in", detail, {"WWW-Authenticate": "Bearer"})
    remember_caller(request, person)
    if not key and request.method not in _SAFE:
        check_origin(request, settings)
    _slow_down(limits, f"use:{person.user_id or person.key_id}", settings.requests_per_minute)
    return person


def allow(role: Role) -> Callable[[Identity], Identity]:
    """Let people through who have this role or a higher one."""

    def check(person: Annotated[Identity, Depends(identity)]) -> Identity:
        if _RANKS.index(person.role) < _RANKS.index(role):
            raise Refusal(403, "not_allowed", f"This needs the role {role} or higher.")
        return person

    return check


Viewer = Annotated[Identity, Depends(allow(Role.VIEWER))]
Reviewer = Annotated[Identity, Depends(allow(Role.REVIEWER))]
Admin = Annotated[Identity, Depends(allow(Role.ADMIN))]


# --- Limits ----------------------------------------------------------------------


def limit_attempts(request: Request, limits: Limiter, email: str, settings: Settings) -> None:
    """Slow down guessing, for one account and for many accounts from one place.

    Counting by address as well keeps a stranger from locking somebody else out.
    """
    address = request.client.host if request.client else "unknown"
    account = hashlib.sha256(email.strip().lower().encode()).hexdigest()[:16]
    most = settings.login_attempts_per_minute
    _slow_down(limits, f"login:{address}", most * _PER_ADDRESS)
    _slow_down(limits, f"login:{address}:{account}", most)


def _slow_down(limits: Limiter, key: str, most: int) -> None:
    if wait := limits.take(key, most):
        detail = f"Too many requests. Try again in {wait} seconds."
        raise Refusal(429, "too_many_requests", detail, {"Retry-After": str(wait)})
