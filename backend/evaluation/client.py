"""A small client for a running installation.

The evaluation only does what any other program could do over the same API, so what it
measures is what a user gets: upload, queue, workers, database and all.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from pathlib import Path
from typing import Any, Self

import httpx

from docintel.domain.invoice import Invoice
from evaluation.scoring import Found

ENDED = frozenset({"completed", "needs_review", "failed"})
NOT_ANSWERING = frozenset({"not_set_up", "not_authorised", "unknown_model", "out_of_credit"})
"""Why the AI model reads no document at all until somebody has changed something."""
AT_ONCE = 8
SHOWN_AT_ONCE = 100


class Installation:
    def __init__(self, url: str, email: str, password: str, origin: str) -> None:
        self._http = httpx.Client(base_url=url, headers={"Origin": origin}, timeout=300)
        self._call("POST", "/v1/auth/login", json={"email": email, "password": password})
        self._pool = ThreadPoolExecutor(AT_ONCE)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._pool.shutdown()
        self._http.close()

    def _call(self, method: str, path: str, **options: Any) -> Any:
        while True:
            answer = self._http.request(method, path, **options)
            if answer.status_code != httpx.codes.TOO_MANY_REQUESTS:
                answer.raise_for_status()
                return answer.json()
            time.sleep(int(answer.headers["Retry-After"]))

    def get(self, path: str, **params: Any) -> Any:
        return self._call("GET", path, params=params)

    # --- Files ---------------------------------------------------------------

    def documents(self) -> list[dict[str, Any]]:
        """Every document there is, newest first."""
        found: list[dict[str, Any]] = []
        before = None
        while before or not found:
            more = {"before": before} if before else {}
            page = self.get("/v1/documents", limit=SHOWN_AT_ONCE, **more)
            found += page["items"]
            before = page["next"]
            if before is None:
                break
        return found

    def upload(self, files: Sequence[Path]) -> list[dict[str, Any]]:
        """Send files and return what was said about each of them."""
        results = []
        for some in batched(files, 50):
            opened = [file.open("rb") for file in some]
            try:
                parts = [
                    ("files", (file.name, one)) for file, one in zip(some, opened, strict=True)
                ]
                results += self._call("POST", "/v1/documents", files=parts)["results"]
            finally:
                for one in opened:
                    one.close()
        return results

    def wait(
        self,
        ids: Iterable[str],
        *,
        searchable: bool = False,
        every: float = 0.25,
        seconds: float = 3600,
    ) -> dict[str, dict[str, Any]]:
        """Wait until every one of these documents has ended, and return them.

        ``searchable`` waits until all of their text can be searched as well.
        """
        waiting, ended = set(ids), {}
        ends = time.monotonic() + seconds
        while waiting:
            before = None
            seen = set()
            while waiting - seen:
                page = self.get(
                    "/v1/documents",
                    limit=SHOWN_AT_ONCE,
                    **({"before": before} if before else {}),
                )
                for document in page["items"]:
                    seen.add(document["id"])
                    done = document["indexed"] or document["status"] == "failed" or not searchable
                    if document["id"] in waiting and document["error_code"] in NOT_ANSWERING:
                        raise SystemExit(
                            "The AI model can't be asked any more, so this part isn't kept. "
                            f"{document['error_message']}"
                        )
                    if document["id"] in waiting and document["status"] in ENDED and done:
                        ended[document["id"]] = document
                waiting -= ended.keys()
                before = page["next"]
                if before is None:
                    break
            if waiting:
                if time.monotonic() > ends:
                    raise TimeoutError(f"{len(waiting)} documents are not ready yet.")
                time.sleep(every)
        return ended

    def words(self, document_id: str, page: int) -> list[str]:
        content = self.get(f"/v1/documents/{document_id}/pages/{page}")
        return [word for word, *_ in content["words"]]

    # --- Invoices ------------------------------------------------------------

    def invoices(self, document_id: str) -> list[Found]:
        """Every invoice of a document, in the order of the file."""
        ids: list[str] = []
        more = True
        while more:
            page = self.get(f"/v1/documents/{document_id}/records", limit=100, offset=len(ids))
            ids += [record["id"] for record in page["items"]]
            more = page["more"]
        return [
            read_back(record)
            for record in self._pool.map(lambda one: self.get(f"/v1/records/{one}"), ids)
        ]

    def search(self, question: str, limit: int = 10) -> tuple[list[dict[str, Any]], float]:
        """The best hits, and how many seconds they took."""
        started = time.perf_counter()
        hits = self.get("/v1/search", q=question, limit=limit)["hits"]
        return hits, time.perf_counter() - started

    # --- Comparisons ---------------------------------------------------------

    def compare(self, left: str, right: str) -> tuple[list[dict[str, Any]], float]:
        """Every pair of a new comparison, and how many seconds that took."""
        started = time.perf_counter()
        report = self._call(
            "POST", "/v1/comparisons", json={"name": "", "left": [left], "right": [right]}
        )
        seconds = time.perf_counter() - started
        pairs: list[dict[str, Any]] = []
        more = True
        while more:
            path = f"/v1/comparisons/{report['id']}/pairs"
            page = self.get(path, limit=100, offset=len(pairs))
            pairs += page["pairs"]
            more = page["more"]
        return pairs, seconds


def read_back(record: dict[str, Any]) -> Found:
    """An invoice as the API describes it."""
    invoice = Invoice.model_validate(
        {
            "document_type": record["document_type"],
            "line_items": record["line_items"],
            **record["fields"],
        }
    )
    return Found(
        invoice=invoice,
        flagged=record["review_status"] == "needs_review",
        problems=frozenset(
            f"missing_field:{issue['field']}" if issue["code"] == "missing_field" else issue["code"]
            for issue in record["issues"]
            if issue["severity"] != "info"
        ),
        id=record["id"],
        model=record["model"],
    )
