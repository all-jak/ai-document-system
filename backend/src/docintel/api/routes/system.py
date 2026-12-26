"""Jobs, live progress, numbers and health."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterable
from typing import Annotated, Literal
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from docintel.api import schemas
from docintel.api.access import Limits, Reviewer, Viewer, Work
from docintel.api.events import Hub
from docintel.api.metrics import Metrics
from docintel.db.types import JobStatus
from docintel.domain.currency import CURRENCY_CODES
from docintel.pipeline.files import SUPPORTED_EXTENSIONS
from docintel.services import documents, library, overview
from docintel.services.comparisons import MOST_FILES

log = structlog.get_logger(__name__)

router = APIRouter(tags=["System"])

LONGEST_STREAM = 15 * 60
"""Seconds. Then the browser connects again, which also checks that it is still signed in."""


@router.get("/v1/options", summary="Get the limits and choices of this installation")
def get_options(person: Viewer, work: Work) -> schemas.Options:
    settings = work.settings
    return schemas.Options(
        max_upload_mb=settings.max_upload_mb,
        max_files_per_upload=settings.max_files_per_upload,
        max_files_per_comparison=MOST_FILES,
        extensions=list(SUPPORTED_EXTENSIONS),
        currencies=sorted(CURRENCY_CODES),
    )


@router.get("/v1/stats", summary="Get the numbers of the day")
def get_stats(person: Viewer, work: Work) -> schemas.Stats:
    with work.database.session() as session:
        return schemas.Stats(
            documents=overview.documents(session),
            records=overview.records(session),
            steps=schemas.Steps.model_validate(overview.steps(session)),
            last_day=schemas.LastDay.model_validate(overview.last_day(session)),
        )


@router.get("/v1/jobs", summary="List jobs")
def list_jobs(
    person: Viewer,
    work: Work,
    status: JobStatus | None = None,
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> schemas.Jobs:
    """The steps of processing, newest first. Those that wait come in the order in which they
    will be done. For more of them, send ``next`` as the ``cursor``."""
    found = library.jobs(work, status=status, after=cursor, limit=limit)
    return schemas.Jobs(
        items=[schemas.QueuedJob.of(step) for step in found.items],
        next=found.items[-1].job.id if found.more else None,
    )


@router.post("/v1/jobs/retry", status_code=202, summary="Try all failed jobs again")
def retry_all_jobs(person: Reviewer, work: Work) -> schemas.TriedAgain:
    """The oldest go first. ``left`` counts the documents that need another request."""
    started, left = documents.retry_all(work, user_id=person.user_id)
    return schemas.TriedAgain(documents=started, left=left)


@router.post("/v1/jobs/{job_id}/retry", status_code=202, summary="Try a failed job again")
def retry_job(person: Reviewer, work: Work, job_id: UUID) -> schemas.DocumentDetail:
    """Whatever else has failed in the same document is tried again as well."""
    document_id = documents.retry(work, job_id, user_id=person.user_id)
    return schemas.DocumentDetail.of(library.document(work, document_id))


def _pass_on_unchanged(response: Response) -> None:
    """A proxy that compresses what passes would hold news back until it has enough of it."""
    response.headers["Cache-Control"] = "no-transform"


@router.get(
    "/v1/events",
    summary="Follow the progress of all documents",
    response_class=EventSourceResponse,
    dependencies=[Depends(_pass_on_unchanged)],
)
async def follow_progress(person: Viewer, request: Request) -> AsyncIterable[ServerSentEvent]:
    """Sends the state of a document whenever it changes.

    The event ``ready`` says that nothing is missed from here on, so this is the moment
    to ask for the current state.
    """
    hub: Hub = request.app.state.hub
    ends = time.monotonic() + LONGEST_STREAM
    async with hub.listen() as inbox:
        while (left := ends - time.monotonic()) > 0:
            try:
                yield await asyncio.wait_for(inbox.get(), left)
            except TimeoutError:
                return


# --- For operators ---------------------------------------------------------------


class Alive(BaseModel):
    status: Literal["ok"] = "ok"


class Ready(BaseModel):
    database: Literal["ok", "unreachable"]
    redis: Literal["ok", "unreachable"]
    """Without Redis, uploads are accepted and processed later."""


@router.get("/healthz", summary="Check that the server runs")
def is_alive() -> Alive:
    return Alive()


@router.get("/readyz", summary="Check that the server can do its work")
def is_ready(work: Work, limits: Limits, response: Response) -> Ready:
    try:
        with work.database.session() as session:
            session.execute(text("SELECT 1"))
        database = "ok"
    except SQLAlchemyError as error:
        log.warning("database_unreachable", reason=str(error))
        database = "unreachable"
        response.status_code = 503
    return Ready(database=database, redis="ok" if limits.reachable() else "unreachable")


@router.get("/metrics", summary="Get numbers for Prometheus", response_class=Response)
def get_metrics(person: Viewer, request: Request) -> Response:
    metrics: Metrics = request.app.state.metrics
    return Response(metrics.text(), media_type="text/plain; version=0.0.4")
