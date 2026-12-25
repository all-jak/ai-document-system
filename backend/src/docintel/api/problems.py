"""Errors in one format for people and programs, as described in RFC 9457."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from http import HTTPStatus

import structlog
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException as AnyHTTPException

from docintel.pipeline.errors import DocumentError
from docintel.services.errors import Conflict, Invalid, NotFound, ServiceError

log = structlog.get_logger(__name__)


class FieldError(BaseModel):
    field: str
    """Dotted for nested values, such as ``line_items.0.amount``."""
    message: str


class Problem(BaseModel):
    type: str = "about:blank"
    title: str
    status: int
    detail: str
    """What went wrong, in words for the person who made the request."""
    code: str
    """The same in words for programs. It does not change when the wording does."""
    errors: list[FieldError] = []
    request_id: str


class Refusal(HTTPException):
    """A request that ends before it reaches a service."""

    def __init__(
        self, status: int, code: str, detail: str, headers: Mapping[str, str] | None = None
    ) -> None:
        super().__init__(status, detail, dict(headers or {}))
        self.code = code


def answer(
    request_id: str,
    status: int,
    code: str,
    detail: str,
    *,
    errors: Iterable[FieldError] = (),
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    problem = Problem(
        title=HTTPStatus(status).phrase,
        status=status,
        detail=detail,
        code=code,
        errors=list(errors),
        request_id=request_id,
    )
    return JSONResponse(problem.model_dump(), status, headers, "application/problem+json")


def _refused(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, AnyHTTPException)  # noqa: S101 - what it is registered for
    phrase = HTTPStatus(error.status_code).phrase
    code = error.code if isinstance(error, Refusal) else phrase.lower().replace(" ", "_")
    detail = error.detail if error.detail != phrase else f"{phrase}: {request.url.path}"
    return answer(request.state.request_id, error.status_code, code, detail, headers=error.headers)


def _not_carried_out(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, ServiceError)  # noqa: S101
    errors: list[FieldError] = []
    match error:
        case NotFound():
            status = 404
        case Conflict(code="changed_meanwhile"):
            status = 412
        case Conflict():
            status = 409
        case Invalid(field=field):
            status = 422
            errors = [FieldError(field=field, message=error.message)] if field else []
        case _:
            status = 400
    return answer(request.state.request_id, status, error.code, error.message, errors=errors)


def _not_readable(request: Request, error: Exception) -> JSONResponse:
    """A page that is damaged, or a file that is gone."""
    assert isinstance(error, DocumentError)  # noqa: S101
    return answer(request.state.request_id, 404, error.code, error.message)


def _not_valid(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)  # noqa: S101
    errors = [
        FieldError(field=".".join(str(part) for part in one["loc"][1:]), message=one["msg"])
        for one in error.errors()
    ]
    detail = "Some values in this request are not valid."
    return answer(request.state.request_id, 422, "invalid_request", detail, errors=errors)


def _not_storable(request: Request, error: Exception) -> JSONResponse:
    """The database knows best what it can't take, such as a text with a NUL character."""
    log.warning("value_refused", exc_info=error)
    detail = "A value in this request can't be stored or searched for."
    return answer(request.state.request_id, 422, "invalid_request", detail)


def add_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AnyHTTPException, _refused)
    app.add_exception_handler(ServiceError, _not_carried_out)
    app.add_exception_handler(DocumentError, _not_readable)
    app.add_exception_handler(RequestValidationError, _not_valid)
    app.add_exception_handler(DataError, _not_storable)
