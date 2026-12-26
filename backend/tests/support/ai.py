"""Stand-ins for an AI model, so that no test ever asks a real one."""

from __future__ import annotations

import json
import re
import sys
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from pydantic_ai import models
from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from docintel.extraction.ai import Assistant, prompt
from docintel.extraction.answers import InvoiceAnswer

__all__ = ["make_assistant", "provider"]

PROMPTS = ("invoice", "pages", "sheet")

models.ALLOW_MODEL_REQUESTS = False


@dataclass(frozen=True)
class Asked:
    """What one request put before the model."""

    instructions: str
    text: str
    pictures: list[bytes]
    complaint: str | None
    """What was wrong with the answer before, if the model was asked again."""

    @property
    def task(self) -> str | None:
        """Which of the prompts it came with."""
        return next((name for name in PROMPTS if prompt(name) == self.instructions), None)

    @property
    def pages(self) -> list[int]:
        """The numbers of the pages that were shown."""
        return [int(number) for number in re.findall(r'<page number="(\d+)">', self.text)]


def _asked(messages: list[ModelMessage], info: AgentInfo) -> Asked:
    texts, pictures, complaint = [], [], None
    for message in messages:
        for part in message.parts if isinstance(message, ModelRequest) else ():
            if isinstance(part, RetryPromptPart | ToolReturnPart):
                complaint = str(part.content)
            elif isinstance(part, UserPromptPart):
                content = [part.content] if isinstance(part.content, str) else part.content
                texts += [one for one in content if isinstance(one, str)]
                pictures += [one.data for one in content if isinstance(one, BinaryContent)]
    return Asked(info.instructions or "", "\n".join(texts), pictures, complaint)


type Answering = Callable[[Asked], dict[str, Any] | Exception]


def at(line: int, text: str, doubt: str | None = None, **more: object) -> dict[str, Any]:
    """A printed value in an answer."""
    return {"label": None, "text": text, "line": line, "doubt": doubt, **more}


def date_at(line: int, text: str, iso: str | None = None, **more: object) -> dict[str, Any]:
    return at(line, text, **{"country": None, "iso": iso, **more})


def tax_at(line: int, text: str, rate: str | None = None, included: bool = False) -> dict[str, Any]:
    return at(line, text, rate=rate, included=included)


def item_at(line: int, description: str | None = None, **more: object) -> dict[str, Any]:
    cells = dict.fromkeys(("quantity", "unit_price", "discount", "discount_rate", "amount"))
    empty = {"line": line, "doubt": None, **cells, "tax_rates": [], "taxes": []}
    return {**empty, "description": description, **more}


def invoice_answer(**given: object) -> dict[str, Any]:
    """The answer for a document that prints nothing but what is given."""
    empty: dict[str, Any] = dict.fromkeys(InvoiceAnswer.model_fields)
    names = ("other_documents", "other_dates", "taxes", "charges", "line_items")
    lists: dict[str, Any] = {name: [] for name in names}
    return empty | {"document_type": "invoice"} | lists | given


def column_at(column: str, holds: str, doubt: str | None = None) -> dict[str, Any]:
    return {"column": column, "holds": holds, "doubt": doubt}


def sign_at(cell: str, text: str, code: str) -> dict[str, Any]:
    """A sign or a word for a currency, and the cell it stands in."""
    return {"cell": cell, "text": text, "code": code}


def list_at(
    first_row: int,
    *columns: dict[str, Any],
    of: str = "invoice",
    order: str | None = None,
    currencies: Sequence[dict[str, Any]] = (),
    **holds: str,
) -> dict[str, Any]:
    """A list in a sheet. What its columns hold can be given by their letters."""
    return {
        "first_row": first_row,
        "one_row_is": of,
        "columns": [*columns, *(column_at(letter, held) for letter, held in holds.items())],
        "date_order": order,
        "currencies": [*currencies],
    }


def sheet_answer(
    *lists: dict[str, Any], kind: str = "list", other_rows: Sequence[int] = ()
) -> dict[str, Any]:
    return {"kind": kind, "lists": [*lists], "other_rows": [*other_rows]}


class StandIn:
    """Answers from a function in place of a model, and remembers what it was asked."""

    def __init__(self, answer: Answering, name: str = "stand-in") -> None:
        self.asked: list[Asked] = []
        self._answer = answer
        self.model = FunctionModel(self._respond, model_name=name)

    def _respond(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        asked = _asked(messages, info)
        self.asked.append(asked)
        answer = self._answer(asked)
        if isinstance(answer, Exception):
            raise answer
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, answer)])


@pytest.fixture
def make_assistant() -> Iterator[Callable[..., Assistant]]:
    """Assistants that wait for nothing between their attempts and are closed after the test."""
    made: list[Assistant] = []

    def make(model, **options) -> Assistant:
        assistant = Assistant(getattr(model, "model", model), **{"first_delay": 0, **options})
        made.append(assistant)
        return assistant

    yield make
    for assistant in made:
        assistant.close()


type Response = tuple[int, dict[str, Any], dict[str, str]]
"""The status, the body and further headers."""
type Respond = Callable[[str, dict[str, str], dict[str, Any]], Response]
"""Answers a request to a path, with its headers and its body."""


class _Server(ThreadingHTTPServer):
    def handle_error(self, *request: Any) -> None:
        """A worker that is stopped hangs up. Nobody has to hear about that."""
        if not isinstance(sys.exception(), ConnectionError):
            super().handle_error(*request)


@contextmanager
def web_server(respond: Respond, port: int = 0, host: str = "127.0.0.1") -> Iterator[str]:
    """A server on this computer in place of a provider's. Yields its address."""

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("content-length", 0)))
            headers = {name.lower(): value for name, value in self.headers.items()}
            self._send(*respond(self.path, headers, json.loads(body)))

        def do_GET(self) -> None:
            self._send(200, {"status": "ready"}, {})

        def _send(self, status: int, answer: dict[str, Any], extra: dict[str, str]) -> None:
            data = json.dumps(answer).encode()
            self.send_response(status)
            for name, value in {"content-type": "application/json", **extra}.items():
                self.send_header(name, value)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_: object) -> None: ...

    server = _Server((host, port), Handler)
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def completion(tool: str, answer: dict[str, Any]) -> dict[str, Any]:
    """An answer in the form that OpenAI gave it."""
    call = {"name": tool, "arguments": json.dumps(answer)}
    message = {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": "1", "type": "function", "function": call}],
    }
    return {
        "id": "1",
        "object": "chat.completion",
        "created": 1,
        "model": "stand-in",
        "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


@dataclass
class Provider:
    """Gives its answers in turn, the last one for good."""

    url: str = ""
    answers: list[Response] = field(default_factory=list)
    requests: list[tuple[str, dict[str, str], dict[str, Any]]] = field(default_factory=list)

    def answer(self, status: int, body: dict[str, Any], **headers: str) -> None:
        named = {name.replace("_", "-"): value for name, value in headers.items()}
        self.answers.append((status, body, named))

    def respond(self, *request) -> Response:
        self.requests.append(request)
        return self.answers[min(len(self.requests), len(self.answers)) - 1]


@pytest.fixture
def provider(monkeypatch) -> Iterator[Provider]:
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", True)
    given = Provider()
    with web_server(given.respond) as given.url:
        yield given
