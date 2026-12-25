"""The HTTP API.

Start it with ``uvicorn --factory docintel.api.app:serve``.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI

from docintel.api.events import Hub
from docintel.api.limits import Limiter
from docintel.api.metrics import Metrics
from docintel.api.middleware import EveryRequest
from docintel.api.problems import Problem, add_handlers
from docintel.api.routes import auth, comparisons, docs, documents, records, search, system
from docintel.logs import configure_logging
from docintel.runtime import Runtime
from docintel.settings import get_settings

log = structlog.get_logger(__name__)


def serve() -> FastAPI:
    """The app with everything it needs, as a server process starts it."""
    settings = get_settings()
    configure_logging(settings)
    return create_app(Runtime.connect(settings))


def create_app(runtime: Runtime) -> FastAPI:
    settings = runtime.settings
    hub = Hub(settings.redis_url)
    limiter = Limiter(settings.redis_url)
    metrics = Metrics(runtime.database)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        warming = asyncio.create_task(asyncio.to_thread(_warm_up, runtime))
        yield
        await warming
        await hub.close()
        limiter.close()
        runtime.database.dispose()

    app = FastAPI(
        title="AI Doc System",
        version="1",
        summary="Reads invoices from documents, checks them, and finds them again.",
        lifespan=lifespan,
        docs_url=None,  # there is one of our own
        redoc_url=None,
        generate_unique_id_function=lambda route: route.name,
        responses={"default": {"model": Problem, "description": "The request failed."}},
    )
    app.state.runtime = runtime
    app.state.hub = hub
    app.state.limiter = limiter
    app.state.metrics = metrics
    add_handlers(app)
    for part in (auth, documents, records, search, comparisons, system, docs):
        app.include_router(part.router)
    largest = {documents.UPLOAD: settings.max_request_mb * 1024 * 1024}
    app.add_middleware(EveryRequest, metrics=metrics, largest=largest)
    return app


def _warm_up(runtime: Runtime) -> None:
    """Load the model now, so that the first person who searches does not wait for it."""
    try:
        runtime.embedder.embed(["warm up"])
    except Exception:
        log.exception("embedder_not_loaded")
