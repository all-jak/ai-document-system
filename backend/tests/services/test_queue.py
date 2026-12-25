import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import pytest
import redis
from celery.exceptions import Reject

from docintel import worker
from docintel.db.models import Document
from docintel.db.types import DocumentStatus, JobKind
from docintel.live import CHANNEL, RedisLive
from docintel.processing.queue import QUEUES, CeleryQueue, create_app
from docintel.processing.runner import Runner
from docintel.runtime import Runtime
from docintel.services import documents
from tests.support import model_server
from tests.support.ai import web_server
from tests.support.files import invoice_pdf

pytestmark = pytest.mark.services


@pytest.fixture
def connected(settings, redis_url):
    return settings.model_copy(update={"redis_url": redis_url})


@pytest.fixture
def app(connected):
    return create_app(connected)


def take(app, kind, count):
    """Receive jobs the way a worker does."""
    with app.connection_for_read() as connection:
        waiting = connection.SimpleQueue(app.amqp.queues[QUEUES[kind]])
        taken = []
        for _ in range(count):
            message = waiting.get(timeout=5)
            message.ack()
            taken.append(message.payload[0][0])
        waiting.close()
    return taken


def test_small_documents_overtake_large_ones(app):
    queue = CeleryQueue(app)
    large, small, medium, other = (uuid4() for _ in range(4))
    queue.send(large, JobKind.READ, 9, 0)
    queue.send(small, JobKind.READ, 0, 0)
    queue.send(medium, JobKind.READ, 3, 0)
    queue.send(other, JobKind.EXTRACT, 0, 0)
    assert take(app, JobKind.READ, 3) == [str(small), str(medium), str(large)]
    assert take(app, JobKind.EXTRACT, 1) == [str(other)]


def test_the_queue_knows_when_it_is_empty(app):
    queue = CeleryQueue(app)
    assert queue.is_empty(JobKind.READ)
    queue.send(uuid4(), JobKind.READ, 9, 0)
    assert not queue.is_empty(JobKind.READ)
    assert queue.is_empty(JobKind.EXTRACT)
    take(app, JobKind.READ, 1)
    assert queue.is_empty(JobKind.READ)


def test_a_queue_that_is_down_is_noticed_soon(settings):
    queue = CeleryQueue(create_app(settings))
    started = time.monotonic()
    with pytest.raises(Exception, match=r".+"):
        queue.send(uuid4(), JobKind.READ, 0, 0)
    assert time.monotonic() - started < 10


def test_progress_reaches_whoever_listens(redis_url):
    with redis.Redis.from_url(redis_url) as client, client.pubsub() as listener:
        listener.subscribe(CHANNEL)
        assert listener.get_message(timeout=5)["type"] == "subscribe"
        RedisLive(redis_url).publish({"id": "1", "status": DocumentStatus.QUEUED})
        message = listener.get_message(timeout=5)
    assert json.loads(message["data"]) == {"id": "1", "status": "queued"}


def test_losing_a_live_message_does_no_harm():
    RedisLive("redis://127.0.0.1:1/0").publish({"id": "1"})


@pytest.fixture
def model():
    with web_server(model_server.respond) as address:
        yield address


def test_a_worker_process_takes_a_document_through_every_stage(
    connected, database, redis_url, tmp_path, model
):
    environment = {
        **os.environ,
        "DOCINTEL_DATABASE_URL": connected.database_url,
        "DOCINTEL_REDIS_URL": redis_url,
        "DOCINTEL_STORAGE_DIR": str(connected.storage_dir),
        "DOCINTEL_AI_MODEL": model_server.MODEL,
        "DOCINTEL_AI_BASE_URL": f"{model}/v1",
        "DOCINTEL_AI_API_KEY": "none",
    }
    log = tmp_path / "worker.log"
    command = [sys.executable, "-m", "celery", "-A", "docintel.worker", "worker", "--pool=solo"]
    with log.open("w") as output:
        process = subprocess.Popen(
            [*command, "-Q", ",".join(sorted(set(QUEUES.values())))],
            env=environment,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
    try:
        runtime = Runtime.connect(connected, database=database)
        upload = documents.accept(runtime, "batch.pdf", io.BytesIO(invoice_pdf(3, 4)))
        document = _wait_for(database, upload.document_id)
        assert document, log.read_text(errors="replace")[-3000:]
        assert document.status is DocumentStatus.COMPLETED
        assert document.invoices_done == 2
    finally:
        process.terminate()
        process.wait(20)


def _wait_for(database, document_id, seconds=60):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        with database.session() as session:
            document = session.get_one(Document, document_id)
        if document.indexed_at or document.status is DocumentStatus.FAILED:
            return document
        time.sleep(0.2)
    return None


def test_a_job_goes_back_in_line_while_the_database_cannot_be_reached(settings, monkeypatch):
    nowhere = settings.model_copy(
        update={"database_url": "postgresql+psycopg://nobody@127.0.0.1:1/nothing"}
    )
    runtime = Runtime(nowhere, queue=None, live=None)
    monkeypatch.setattr(worker, "runner", lambda: Runner(runtime))
    monkeypatch.setattr(worker, "PAUSE", 0)
    with pytest.raises(Reject) as caught:
        worker.run(str(uuid4()))
    assert caught.value.requeue


def test_the_worker_module_does_not_connect_to_anything_by_itself():
    """Processes are forked from it, and they must not share connections."""
    assert Path(worker.__file__).name == "worker.py"
    assert worker.prepared() is None
