"""What a process needs to do its work, created once when it starts."""

from __future__ import annotations

from collections.abc import Sequence
from functools import cached_property
from typing import TYPE_CHECKING, Any, Protocol, Self
from uuid import UUID

import numpy as np

from docintel.db.models import Document
from docintel.db.session import Database
from docintel.processing import jobs
from docintel.settings import Settings
from docintel.storage import Storage, open_storage

if TYPE_CHECKING:
    from docintel.extraction.ai import Assistant


class Embedder(Protocol):
    @property
    def name(self) -> str:
        """Vectors of different models can't be compared."""
        ...

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]: ...


class Live(Protocol):
    """Tells open browsers what is happening. Losing a message does no harm."""

    def publish(self, message: dict[str, Any]) -> None: ...


class Runtime:
    """Models are only loaded by the processes that use them."""

    def __init__(
        self,
        settings: Settings,
        *,
        queue: jobs.Queue,
        live: Live,
        database: Database | None = None,
        embedder: Embedder | None = None,
    ) -> None:
        self.settings = settings
        self.queue = queue
        self.live = live
        self.database = database or Database.from_settings(settings)
        self._embedder = embedder

    @classmethod
    def connect(cls, settings: Settings, database: Database | None = None) -> Self:
        """With the real queue and live channel, as the server and the workers need it."""
        from docintel.live import RedisLive
        from docintel.processing.queue import CeleryQueue, create_app

        queue = CeleryQueue(create_app(settings))
        return cls(settings, queue=queue, live=RedisLive(settings.redis_url), database=database)

    @cached_property
    def storage(self) -> Storage:
        return open_storage(self.settings)

    @cached_property
    def assistant(self) -> Assistant:
        """Asks the AI model that the settings name."""
        from docintel.extraction.ai import Assistant, choose_model

        model = choose_model(self.settings)
        return Assistant(model, at_once=self.settings.ai_requests_at_once)

    @cached_property
    def embedder(self) -> Embedder:
        if self._embedder:
            return self._embedder
        from docintel.services.embedding import LocalEmbedder

        return LocalEmbedder(self.settings.embedding_model, self.settings.model_dir)

    def dispatch(self, document_id: UUID | None = None) -> None:
        """Send the jobs that a committed transaction has created."""
        jobs.dispatch(self.database, self.queue, document_id)

    def announce(self, document: Document) -> None:
        self.live.publish(progress(document))


def progress(document: Document) -> dict[str, Any]:
    """The part of a document that changes while it is processed."""
    return {
        "id": str(document.id),
        "status": document.status,
        "stage": document.stage,
        "run": document.run,
        "page_count": document.page_count,
        "pages_done": document.pages_done,
        "pages_failed": document.pages_failed,
        "invoices_expected": document.invoices_expected,
        "invoices_done": document.invoices_done,
        "error_message": document.error_message,
        "indexed": document.indexed_at is not None,
    }
