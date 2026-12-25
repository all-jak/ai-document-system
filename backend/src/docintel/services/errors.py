"""Requests that can't be carried out, with a reason for the person who made them."""

from __future__ import annotations


class ServiceError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class NotFound(ServiceError):
    """There is no such thing, or not any more."""


class Conflict(ServiceError):
    """The request made sense, but not for the current state."""


class Invalid(ServiceError):
    """The request itself is wrong. ``field`` says where."""

    def __init__(self, code: str, message: str, field: str | None = None) -> None:
        super().__init__(code, message)
        self.field = field
