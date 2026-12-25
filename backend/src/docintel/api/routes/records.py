"""Reviewing invoices: reading, correcting and deciding."""

from __future__ import annotations

import re
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header, Query, Response
from fastapi.responses import StreamingResponse

from docintel.api import schemas
from docintel.api.access import Reviewer, Viewer, Work
from docintel.api.problems import Refusal
from docintel.runtime import Runtime
from docintel.services import invoices, reviews

router = APIRouter(prefix="/v1", tags=["Invoices"])

CSV: dict[int | str, dict[str, Any]] = {
    200: {"content": {"text/csv": {}}, "description": "A CSV file that opens in Excel."}
}
_VERSION = re.compile(r'"(\d{1,9})"')

IfMatch = Annotated[
    str | None,
    Header(description='The `ETag` of the invoice you are changing, such as `"3"`.'),
]


def csv_file(name: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{name}.csv"'}


def _version(if_match: str | None) -> int:
    """Without the version, one person could overwrite what another has just changed."""
    match = _VERSION.fullmatch(if_match or "")
    if match is None:
        detail = "Send the ETag of the invoice in the header If-Match."
        raise Refusal(428, "version_needed", detail)
    return int(match[1])


def _current(work: Runtime, record_id: UUID, response: Response) -> schemas.RecordDetail:
    full = schemas.RecordDetail.of(invoices.get(work, record_id))
    response.headers["ETag"] = f'"{full.version}"'
    return full


@router.get("/review/next", summary="Get the next invoice to review")
def next_to_review(person: Viewer, work: Work, after: UUID | None = None) -> schemas.NextInvoice:
    """The one that has waited longest, or the next in line ``after`` another."""
    return schemas.NextInvoice.model_validate(invoices.next_to_review(work, after))


@router.get(
    "/records/export.csv",
    summary="Export invoices",
    response_class=StreamingResponse,
    responses=CSV,
)
def export_records(
    person: Viewer, work: Work, filters: Annotated[schemas.Filters, Query()]
) -> StreamingResponse:
    content = invoices.export(work, filters.chosen())
    return StreamingResponse(content, media_type="text/csv", headers=csv_file("invoices"))


@router.get("/records/{record_id}", summary="Get an invoice")
def get_record(
    person: Viewer, work: Work, record_id: UUID, response: Response
) -> schemas.RecordDetail:
    """Every value comes with its status, and with the place in the document it was read from."""
    return _current(work, record_id, response)


@router.patch("/records/{record_id}", summary="Correct an invoice")
def correct_record(
    person: Reviewer,
    work: Work,
    record_id: UUID,
    corrections: schemas.Corrections,
    response: Response,
    if_match: IfMatch = None,
) -> schemas.RecordDetail:
    """Changes values and checks the invoice again. Sending the same value confirms it."""
    version = _version(if_match)
    reviews.correct(work, record_id, version, corrections.changes(), user_id=person.user_id)
    return _current(work, record_id, response)


@router.post("/records/{record_id}/decision", summary="Approve an invoice or set it aside")
def decide_on_record(
    person: Reviewer,
    work: Work,
    record_id: UUID,
    decision: schemas.Decision,
    response: Response,
    if_match: IfMatch = None,
) -> schemas.RecordDetail:
    """``open`` takes a decision back."""
    version = _version(if_match)
    reviews.decide(work, record_id, version, decision.decision, user_id=person.user_id)
    return _current(work, record_id, response)


@router.get("/records/{record_id}/history", summary="See who changed an invoice")
def list_steps(person: Viewer, work: Work, record_id: UUID) -> list[schemas.Step]:
    """Latest first."""
    return [schemas.Step.model_validate(step) for step in invoices.history(work, record_id)]
