"""Check that an installation works from end to end, the way a browser would use it.

    python scripts/smoke_test.py https://localhost --insecure

Signs in, sends an invoice, waits until the AI model has read it, and finds it again. The
account is taken from SMOKE_EMAIL and SMOKE_PASSWORD. Needs nothing but Python.
"""

from __future__ import annotations

import argparse
import json
import os
import ssl
import sys
import time
import uuid
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, HTTPSHandler, Request, build_opener

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "single-invoice.pdf"


class Browser:
    def __init__(self, url: str, insecure: bool) -> None:
        context = ssl.create_default_context()
        if insecure:  # Caddy signs the certificate for localhost itself
            context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        self.url = url.rstrip("/")
        self._open = build_opener(
            HTTPSHandler(context=context), HTTPCookieProcessor(CookieJar())
        ).open

    def get(self, path: str, **params: Any) -> Any:
        return self._send(f"{path}?{urlencode(params)}")

    def post(self, path: str, body: bytes, kind: str) -> Any:
        return self._send(path, body, {"Origin": self.url, "Content-Type": kind})

    def _send(
        self, path: str, body: bytes | None = None, headers: dict[str, str] | None = None
    ) -> Any:
        request = Request(f"{self.url}{path}", body, headers or {})  # noqa: S310 - given by hand
        try:
            with self._open(request, timeout=30) as answer:
                content = answer.read()
                is_json = "json" in answer.headers.get("Content-Type", "")
                return json.loads(content) if is_json else content
        except HTTPError as error:
            text = error.read().decode(errors="replace")[:500]
            raise SystemExit(f"{request.full_url} answered {error.code}: {text}") from None


def check(what: str, holds: object) -> None:
    print(("ok      " if holds else "FAILED  ") + what, flush=True)
    if not holds:
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url")
    parser.add_argument("--insecure", action="store_true", help="accept any certificate")
    chosen = parser.parse_args()
    browser = Browser(chosen.url, chosen.insecure)

    check("the web app shows its sign-in page", b"<form" in browser.get("/login"))

    account = {"email": os.environ["SMOKE_EMAIL"], "password": os.environ["SMOKE_PASSWORD"]}
    browser.post("/api/v1/auth/login", json.dumps(account).encode(), "application/json")
    check("a person can sign in", browser.get("/api/v1/auth/me")["email"] == account["email"])
    check("the web app shows them their inbox", account["email"].encode() in browser.get("/"))

    line = uuid.uuid4().hex
    head = f'Content-Disposition: form-data; name="files"; filename="{SAMPLE.name}"'
    body = f"--{line}\r\n{head}\r\n\r\n".encode() + SAMPLE.read_bytes()
    body += f"\r\n--{line}--\r\n".encode()
    sent = browser.post("/api/v1/documents", body, f"multipart/form-data; boundary={line}")
    [result] = sent["results"]
    check("a file is accepted", result["status"] in ("accepted", "duplicate"))

    path = f"/api/v1/documents/{result['document_id']}"
    ends = time.monotonic() + 120
    while time.monotonic() < ends:
        document = browser.get(path)
        if document["indexed"] or document["status"] == "failed":
            break
        time.sleep(0.5)
    reason = f". {document['error_message']}" if document["error_message"] else ""
    check(f"it is read and ready to be found{reason}", document["indexed"])

    records = browser.get(f"{path}/records")["items"]
    problems = "".join(f". {issue['message']}" for issue in document["issues"])
    check(f"the AI model has found its invoice{problems}", records)
    [record] = records
    check(f"it is number {record['invoice_number']}", record["total"])
    hits = browser.get("/api/v1/search", q=record["invoice_number"])["hits"]
    check("the search finds it", hits and hits[0]["record_id"] == record["id"])


if __name__ == "__main__":
    sys.exit(main())
