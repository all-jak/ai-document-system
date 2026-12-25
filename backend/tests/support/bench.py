"""Runs the whole pipeline in the test process, one job at a time."""

from __future__ import annotations

import hashlib
import io
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest
from sqlalchemy import select

from docintel.db.models import Document, DocumentPage, Event, Job, Record, ValidationIssue
from docintel.db.types import EMBEDDING_SIZE, JobKind
from docintel.extraction.ai import Assistant
from docintel.processing.runner import Runner
from docintel.runtime import Runtime
from docintel.services import documents
from tests.support import papers
from tests.support.ai import Answering, Asked, StandIn

__all__ = ["bench", "make_bench"]


class LineUp:
    """A queue that remembers what it was given."""

    def __init__(self) -> None:
        self.waiting: deque[UUID] = deque()
        self.sent: list[tuple[JobKind, int, float]] = []
        self.down = False

    def send(self, job_id: UUID, kind: JobKind, priority: int, delay: float) -> None:
        if self.down:
            raise ConnectionError("the queue is down")
        self.waiting.append(job_id)
        self.sent.append((kind, priority, delay))

    def is_empty(self, kind: JobKind) -> bool:
        if self.down:
            raise ConnectionError("the queue is down")
        return not self.waiting


class Broadcast:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    def publish(self, message: dict) -> None:
        self.messages.append(message)


class WordHashes:
    """Texts that share words get similar vectors, without loading a model."""

    name = "word hashes"

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]:
        vectors = []
        for text in texts:
            vector = np.full(EMBEDDING_SIZE, 1e-6)
            for word in text.lower().split():
                digest = hashlib.sha256(word.strip(".,;:").encode()).digest()
                vector[int.from_bytes(digest[:4]) % EMBEDDING_SIZE] += 1
            vectors.append(vector / np.linalg.norm(vector))
        return vectors


class Bench:
    def __init__(self, runtime: Runtime, queue: LineUp, live: Broadcast) -> None:
        self.runtime = runtime
        self.queue = queue
        self.live = live
        self.runner = Runner(runtime)
        self.model: StandIn | None = None

    def set_up(self, answering: Answering) -> None:
        """Give the app an AI model."""
        self.model = StandIn(answering)
        at_once = self.runtime.settings.ai_requests_at_once
        self.runtime.assistant = Assistant(self.model.model, at_once=at_once, attempts=1)

    def close(self) -> None:
        if self.model:
            self.runtime.assistant.close()

    def asked(self, task: str) -> list[Asked]:
        """What was put before the model with one of the prompts."""
        return [asked for asked in self.model.asked if asked.task == task]

    def upload(self, filename: str, content: bytes | Path, **options) -> UUID:
        data = content.read_bytes() if isinstance(content, Path) else content
        upload = documents.accept(self.runtime, filename, io.BytesIO(data), **options)
        return upload.document_id

    def step(self) -> None:
        self.runner.run(self.queue.waiting.popleft())

    def run(self) -> None:
        for _ in range(500):
            if not self.queue.waiting:
                return
            self.step()
        raise AssertionError("the jobs never come to an end")

    def process(self, filename: str, content: bytes | Path, **options) -> UUID:
        document_id = self.upload(filename, content, **options)
        self.run()
        return document_id

    def _all(self, query):
        with self.runtime.database.session() as session:
            return list(session.scalars(query))

    def document(self, document_id: UUID) -> Document:
        with self.runtime.database.session() as session:
            return session.get_one(Document, document_id)

    def pages(self, document_id: UUID) -> list[DocumentPage]:
        return self._all(
            select(DocumentPage)
            .where(DocumentPage.document_id == document_id)
            .order_by(DocumentPage.number)
        )

    def records(self, document_id: UUID) -> list[Record]:
        return self._all(
            select(Record).where(Record.document_id == document_id).order_by(Record.position)
        )

    def issues(self, document_id: UUID) -> list[ValidationIssue]:
        return self._all(
            select(ValidationIssue)
            .where(ValidationIssue.document_id == document_id)
            .order_by(ValidationIssue.id)
        )

    def jobs(self, document_id: UUID, kind: JobKind | None = None) -> list[Job]:
        query = select(Job).where(Job.document_id == document_id).order_by(Job.id)
        return self._all(query.where(Job.kind == kind) if kind else query)

    def events(self, document_id: UUID) -> list[Event]:
        return self._all(select(Event).where(Event.document_id == document_id).order_by(Event.id))


def new_bench(settings, database, answering: Answering | None = papers.answer) -> Bench:
    """With stand-ins for the models. No ``answering`` means that no AI model is set up."""
    queue, live = LineUp(), Broadcast()
    runtime = Runtime(settings, queue=queue, live=live, database=database, embedder=WordHashes())
    bench = Bench(runtime, queue, live)
    if answering:
        bench.set_up(answering)
    return bench


@pytest.fixture
def make_bench(settings, database) -> Iterator[Callable[..., Bench]]:
    made: list[Bench] = []

    def make(answering: Answering | None = papers.answer, **changes) -> Bench:
        made.append(new_bench(settings.model_copy(update=changes), database, answering))
        return made[-1]

    yield make
    for bench in made:
        bench.close()


@pytest.fixture
def bench(make_bench) -> Bench:
    return make_bench()
