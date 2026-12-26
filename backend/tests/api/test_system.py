import asyncio
import base64
import hashlib
import json
import re
import socket
import threading
import time

import httpx2
import pytest
import structlog
import uvicorn
from sqlalchemy import select
from starlette.testclient import TestClient

from docintel.api.app import create_app
from docintel.api.middleware import SMALL
from docintel.db.models import User
from docintel.db.session import Database
from docintel.db.types import Role
from docintel.domain.currency import CURRENCY_CODES
from docintel.live import RedisLive
from docintel.runtime import Runtime
from docintel.services import accounts, documents
from tests.api.conftest import PASSWORD, Api
from tests.support.files import invoice_pdf, ledger, text_pdf, with_damaged_page

pytestmark = pytest.mark.services


def test_health_says_whether_the_process_runs_and_readiness_whether_it_can_work(api):
    client = api.client()
    assert client.get("/healthz").json() == {"status": "ok"}
    ready = client.get("/readyz")
    assert (ready.status_code, ready.json()) == (200, {"database": "ok", "redis": "ok"})


def test_an_unreachable_database_makes_the_server_not_ready(api):
    runtime = api.bench.runtime
    lost = Runtime(
        runtime.settings,
        queue=runtime.queue,
        live=runtime.live,
        database=Database("postgresql+psycopg://nobody@127.0.0.1:1/none"),
    )
    app = create_app(lost)
    answer = TestClient(app).get("/readyz")
    app.state.limiter.close()
    assert (answer.status_code, answer.json()["database"]) == (503, "unreachable")


def test_without_redis_the_server_can_still_do_its_work(bench):
    app = create_app(bench.runtime)
    ready = TestClient(app).get("/readyz")
    assert (ready.status_code, ready.json()) == (200, {"database": "ok", "redis": "unreachable"})
    client = Api(app, bench).signed_in()
    assert client.get("/v1/documents").status_code == 200


def test_the_web_app_can_ask_for_the_limits_and_choices(reviewer):
    options = reviewer.get("/v1/options").json()
    currencies = options.pop("currencies")
    assert currencies == sorted(CURRENCY_CODES)
    assert options == {
        "max_upload_mb": 250,
        "max_files_per_upload": 100,
        "max_files_per_comparison": 5000,
        "extensions": [".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".xlsx", ".xls", ".csv"],
    }


def test_metrics_count_requests_and_waiting_work(api, reviewer):
    api.bench.upload("march.pdf", invoice_pdf(1))
    reviewer.get("/v1/documents")
    text = reviewer.get("/metrics").text
    assert re.search(r'http_requests_total\{.*route="/v1/documents".*\} 1\.0', text)
    assert 'docintel_jobs{kind="inspect",status="queued"} 1.0' in text
    assert 'docintel_documents{status="queued"} 1.0' in text
    assert "docintel_oldest_waiting_job_seconds" in text


def test_the_numbers_of_the_day(api, reviewer):
    api.bench.process("march.pdf", invoice_pdf(1))
    api.bench.process("letter.pdf", text_pdf(["Dear partner,", "thank you."]))
    api.bench.upload("april.pdf", invoice_pdf(2))
    stats = reviewer.get("/v1/stats").json()
    assert stats["documents"]["queued"] == 1
    assert sum(stats["documents"].values()) == 3
    assert sum(stats["records"].values()) == 1
    assert stats["last_day"]["documents"] == 2
    assert stats["last_day"]["failed"] == 0
    assert stats["last_day"]["median_seconds"] > 0


def test_the_pages_of_the_day_are_printed_ones(api, reviewer, tmp_path):
    """A workbook is kept in blocks of rows, which nobody calls a page."""
    api.bench.process("batch.pdf", with_damaged_page(invoice_pdf(1, 2, 4), 2))
    api.bench.process("ledger.xlsx", ledger(tmp_path, 3))
    last_day = reviewer.get("/v1/stats").json()["last_day"]
    assert (last_day["documents"], last_day["pages"]) == (2, 2)


def test_the_steps_that_run_wait_and_have_failed_are_counted(api, reviewer):
    assert reviewer.get("/v1/stats").json()["steps"] == {
        "running": 0,
        "waiting": 0,
        "failed": 0,
        "files_with_failures": 0,
        "longest_wait": 0,
    }
    api.bench.process("broken.pdf", b"%PDF-1.7\nthis is no pdf at all, only its name")
    api.bench.upload("march.pdf", invoice_pdf(1))
    steps = reviewer.get("/v1/stats").json()["steps"]
    assert (steps["waiting"], steps["failed"], steps["files_with_failures"]) == (1, 1, 1)
    assert steps["longest_wait"] > 0


def test_a_second_run_tells_nothing_about_how_long_a_document_takes(api, reviewer):
    document_id = api.bench.process("march.pdf", with_damaged_page(invoice_pdf(1, 2), 2))
    documents.reprocess(api.bench.runtime, document_id, "failed")
    api.bench.run()
    last_day = reviewer.get("/v1/stats").json()["last_day"]
    assert (last_day["documents"], last_day["median_seconds"]) == (1, None)


def test_problems_have_one_format(api, reviewer):
    missing = reviewer.get("/v1/nowhere")
    assert missing.headers["content-type"] == "application/problem+json"
    problem = missing.json()
    assert (problem["status"], problem["title"], problem["code"]) == (404, "Not Found", "not_found")
    assert problem["request_id"] == missing.headers["x-request-id"]
    unknown = reviewer.get("/v1/documents/01890000-0000-7000-8000-000000000000").json()
    assert (unknown["code"], unknown["detail"]) == (
        "document_not_found",
        "This document does not exist.",
    )
    assert reviewer.get("/v1/documents/none").json()["errors"][0]["field"] == "document_id"


def test_an_unexpected_error_tells_nothing_about_the_inside(api, reviewer, monkeypatch):
    from docintel.services import search

    def broken(*_, **__):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(search, "search", broken)
    answer = reviewer.get("/v1/search")
    assert answer.status_code == 500
    assert answer.json()["code"] == "internal_error"
    assert "secret" not in answer.text


def test_reading_stops_as_soon_as_a_request_is_too_large(api):
    """The client may not say how much it is going to send."""
    asked = 0
    sent = []

    async def receive():
        nonlocal asked
        asked += 1
        return {"type": "http.request", "body": bytes(SMALL // 4), "more_body": True}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "path": "/v1/auth/login",
        "raw_path": b"/v1/auth/login",
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
    }
    asyncio.run(api.app(scope, receive, send))
    assert sent[0]["status"] == 413
    assert asked == 5


def test_a_request_keeps_the_id_it_came_with(api):
    client = api.client()
    given = client.get("/healthz", headers={"X-Request-ID": "abc-123"})
    assert given.headers["x-request-id"] == "abc-123"
    odd = client.get("/healthz", headers={"X-Request-ID": "x" * 500})
    assert len(odd.headers["x-request-id"]) < 50


def test_the_log_says_who_made_a_request(api, reviewer):
    database = api.bench.runtime.database
    key = accounts.create_key(database, "Ledger", Role.VIEWER)
    with database.session() as session:
        person = str(session.scalars(select(User.id)).one())
    with structlog.testing.capture_logs() as lines:
        reviewer.get("/v1/stats")
        api.client(Authorization=f"Bearer {key}").get("/v1/stats")
        api.client().get("/v1/stats")
        api.client().post(
            "/v1/auth/login", json={"email": "reviewer@example.com", "password": PASSWORD}
        )
    by_person, by_key, by_stranger, signing_in = [e for e in lines if e["event"] == "request"]
    assert by_person["user"] == signing_in["user"] == person
    assert by_key["key"] == str(accounts.by_key(database, key).key_id)
    assert not {"user", "key"} & set(by_stranger)


def test_the_page_that_describes_the_api_runs_only_what_it_was_made_with(api):
    page = api.client().get("/docs")
    assert page.status_code == 200
    loaded = re.findall(r"<(?:script|link)[^>]*(?:src|href)=[^>]*>", page.text)
    assert len(loaded) == 2
    for tag in loaded:
        assert re.search(r"swagger-ui-dist@\d+\.\d+\.\d+/", tag)
        assert 'integrity="sha384-' in tag
        assert "crossorigin" in tag
    [script] = re.findall(r"<script>(.*?)</script>", page.text, re.DOTALL)
    assert "/openapi.json" in script
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    [policy] = re.findall(r"script-src ([^;]*)", page.headers["content-security-policy"])
    assert f"'sha256-{digest}'" in policy
    assert "unsafe" not in policy


def test_answers_are_not_kept_by_anyone_in_between(reviewer):
    headers = reviewer.get("/v1/documents").headers
    assert headers["cache-control"] == "no-store"
    assert headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in headers["content-security-policy"]


def test_the_description_is_complete_enough_for_a_typed_client(api):
    description = api.app.openapi()
    ids = []
    for path, operations in description["paths"].items():
        for method, operation in operations.items():
            ids.append(operation["operationId"])
            assert operation.get("summary"), f"{method} {path}"
            assert operation.get("tags"), f"{method} {path}"
    assert len(ids) == len(set(ids))
    assert "Problem" in description["components"]["schemas"]


def test_open_browsers_hear_about_progress(api, reviewer, redis_url):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = uvicorn.Config(api.app, host="127.0.0.1", port=port, log_config=None)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        while not server.started:
            time.sleep(0.05)
        address = f"http://127.0.0.1:{port}/v1/events"
        with httpx2.stream("GET", address, cookies=dict(reviewer.cookies), timeout=10) as stream:
            assert stream.headers["content-type"].startswith("text/event-stream")
            # A proxy that compresses what passes would hold news back until it has enough of it.
            assert "no-transform" in stream.headers["cache-control"]
            lines = stream.iter_lines()
            assert next(lines) == "event: ready"
            RedisLive(redis_url).publish({"id": "1", "status": "queued"})
            data = next(line for line in lines if line.startswith("data: {"))
        assert json.loads(data.removeprefix("data: ")) == {"id": "1", "status": "queued"}
    finally:
        server.should_exit = True
        thread.join(10)
    assert not thread.is_alive()
