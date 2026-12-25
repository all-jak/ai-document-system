"""The stand-in for the AI model as a server, for processes that can't be handed one.

    python -m tests.support.model_server 8099

It is asked the way OpenAI is, knows the documents in ``samples/``, and says about any other
that it is no invoice. After the port, ``0.0.0.0`` lets containers on this computer ask it too.
"""

from __future__ import annotations

import base64
import sys
import threading
from typing import Any

from evaluation import samples

from tests.support import papers
from tests.support.ai import Asked, Response, completion, web_server

MODEL = "openai-compatible:stand-in"


def respond(path: str, headers: dict[str, str], body: dict[str, Any]) -> Response:
    if not path.endswith("/chat/completions"):
        return 404, {"error": {"message": f"There is nothing at {path}."}}, {}
    answer = papers.answer(_asked(body["messages"]))
    return 200, completion(body["tools"][0]["function"]["name"], answer), {}


def _asked(messages: list[dict[str, Any]]) -> Asked:
    said: dict[str, list[dict[str, Any]]] = {}
    for message in messages:
        content = message.get("content") or []
        parts = [{"type": "text", "text": content}] if isinstance(content, str) else content
        said.setdefault(message["role"], []).extend(parts)

    def texts(*roles: str) -> list[str]:
        parts = (part for role in roles for part in said.get(role, ()))
        return [part["text"] for part in parts if part["type"] == "text"]

    shown = (part for part in said["user"] if part["type"] == "image_url")
    pictures = [base64.b64decode(one["image_url"]["url"].partition(",")[2]) for one in shown]
    complaints = texts("tool")
    return Asked(
        instructions="\n".join(texts("system", "developer")),
        text="\n".join(texts("user")),
        pictures=pictures,
        complaint=complaints[-1] if complaints else None,
    )


def main() -> None:
    port, *host = sys.argv[1:]
    papers.know(*map(papers.paper_of, samples.PRINTED))
    with web_server(respond, int(port), *host) as address:
        print(f"Set DOCINTEL_AI_MODEL={MODEL} and DOCINTEL_AI_BASE_URL={address}/v1", flush=True)
        threading.Event().wait()


if __name__ == "__main__":
    main()
