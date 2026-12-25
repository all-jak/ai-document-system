"""What happens around every request: an id, a size limit, headers, a log line, numbers."""

from __future__ import annotations

import re
import time
import uuid

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from docintel.api.metrics import Metrics
from docintel.api.problems import Refusal, answer

log = structlog.get_logger("docintel.access")

SMALL = 2 * 1024 * 1024
"""Bytes in the body of a request that is not an upload."""

_REQUEST_ID = re.compile(r"[\w.:-]{1,48}")
_QUIET = ("/healthz", "/readyz", "/metrics")
_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class EveryRequest:
    def __init__(self, app: ASGIApp, metrics: Metrics, largest: dict[tuple[str, str], int]) -> None:
        self._app = app
        self._metrics = metrics
        self._largest = largest
        """Exceptions to the size limit, by method and path."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request_id = _request_id(scope)
        scope.setdefault("state", {})["request_id"] = request_id
        started = time.perf_counter()
        status = 0

        async def reply(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                _add_headers(scope, MutableHeaders(scope=message), request_id)
            await send(message)

        with structlog.contextvars.bound_contextvars(request_id=request_id):
            try:
                await self._answer(scope, receive, reply, request_id)
            except Exception:
                log.exception("request_failed")
                if status:  # part of the answer is out, so all that is left is to break it off
                    raise
                detail = "Something went wrong on our side. The request id helps to find out what."
                problem = answer(request_id, 500, "internal_error", detail)
                await problem(scope, receive, reply)
            finally:
                self._report(scope, status, time.perf_counter() - started)

    async def _answer(self, scope: Scope, receive: Receive, send: Send, request_id: str) -> None:
        most = self._largest.get((scope["method"], scope["path"]), SMALL)
        announced = Headers(scope=scope).get("content-length", "")
        if announced.isdecimal() and int(announced) > most:
            error = _too_large(most)
            problem = answer(request_id, error.status_code, error.code, error.detail)
            await problem(scope, receive, send)
            return
        size = 0

        async def receive_some() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > most:
                raise _too_large(most)
            return message

        await self._app(scope, receive_some, send)

    def _report(self, scope: Scope, status: int, seconds: float) -> None:
        # The template, not the address: ids would make every line a number of its own.
        route = getattr(scope.get("route"), "path", "none")
        self._metrics.count(scope["method"], route, status, seconds)
        if scope["path"] not in _QUIET:
            log.info(
                "request",
                method=scope["method"],
                path=scope["path"],
                status=status,
                milliseconds=round(seconds * 1000),
                **scope["state"].get("caller", {}),
            )


def _request_id(scope: Scope) -> str:
    given = Headers(scope=scope).get("x-request-id", "")
    return given if _REQUEST_ID.fullmatch(given) else uuid.uuid4().hex


def _add_headers(scope: Scope, headers: MutableHeaders, request_id: str) -> None:
    headers["X-Request-ID"] = request_id
    for name, value in _HEADERS.items():
        headers.setdefault(name, value)


def _too_large(most: int) -> Refusal:
    limit = f"{most // 1024 // 1024} MB"
    return Refusal(413, "request_too_large", f"Send at most {limit} with one request.")
