"""Signing in and out."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from docintel.api import schemas
from docintel.api.access import (
    Limits,
    Viewer,
    Work,
    check_origin,
    give_cookie,
    limit_attempts,
    remember_caller,
    session_token,
    take_cookie,
)
from docintel.api.problems import Refusal
from docintel.services import accounts

router = APIRouter(prefix="/v1/auth", tags=["People"])


@router.post("/login", summary="Sign in")
def sign_in(
    credentials: schemas.Credentials,
    request: Request,
    response: Response,
    work: Work,
    limits: Limits,
) -> schemas.Me:
    """Sets a cookie that lasts for a working day. Other systems use a key instead."""
    settings = work.settings
    check_origin(request, settings, required=False)
    limit_attempts(request, limits, credentials.email, settings)
    signed_in = accounts.sign_in(
        work.database, credentials.email, credentials.password, hours=settings.session_hours
    )
    if signed_in is None:
        raise Refusal(401, "invalid_credentials", "The email address or the password is wrong.")
    remember_caller(request, signed_in.identity)
    give_cookie(response, signed_in, settings)
    return schemas.Me.model_validate(signed_in.identity)


@router.post("/logout", status_code=204, summary="Sign out")
def sign_out(person: Viewer, request: Request, response: Response, work: Work) -> None:
    if token := session_token(request, work.settings):
        accounts.sign_out(work.database, token)
    take_cookie(response, work.settings)
    # Page images may be cached, so they have to go as well.
    response.headers["Clear-Site-Data"] = '"cache"'


@router.get("/me", summary="Who am I")
def who_am_i(person: Viewer) -> schemas.Me:
    return schemas.Me.model_validate(person)
