"""Checking two sets of documents against each other."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Query
from fastapi.responses import StreamingResponse

from docintel.api import schemas
from docintel.api.access import Reviewer, Viewer, Work
from docintel.api.routes.records import CSV, csv_file
from docintel.domain.reconcile import PairStatus
from docintel.services import comparisons

router = APIRouter(prefix="/v1/comparisons", tags=["Comparisons"])


@router.post("", status_code=201, summary="Compare two sets of documents")
def compare_documents(
    person: Reviewer, work: Work, wanted: schemas.NewComparison
) -> schemas.ComparisonDetail:
    """For example invoices as PDF against a ledger in Excel, or two sets of PDFs."""
    report_id = comparisons.compare(
        work, wanted.name, wanted.left, wanted.right, user_id=person.user_id
    )
    return schemas.ComparisonDetail.of(comparisons.get(work, report_id))


@router.get("", summary="List comparisons")
def list_comparisons(
    person: Viewer,
    work: Work,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> schemas.Comparisons:
    """Newest first."""
    return schemas.Comparisons.model_validate(comparisons.latest(work, limit, offset))


@router.get("/{comparison_id}", summary="Get the summary of a comparison")
def get_comparison(person: Viewer, work: Work, comparison_id: UUID) -> schemas.ComparisonDetail:
    return schemas.ComparisonDetail.of(
        comparisons.get(work, comparison_id),
        outdated=comparisons.is_outdated(work, comparison_id),
    )


@router.get("/{comparison_id}/pairs", summary="List what was compared")
def list_pairs(
    person: Viewer,
    work: Work,
    comparison_id: UUID,
    status: PairStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> schemas.Pairs:
    """In the order of the left side, then what only the right side has."""
    found = comparisons.pairs(work, comparison_id, status, limit, offset)
    return schemas.Pairs(pairs=[schemas.Pair.of(pair) for pair in found.pairs], more=found.more)


@router.get("/{comparison_id}/pairs/{position}", summary="Get one pair and its neighbours")
def get_pair(
    person: Viewer,
    work: Work,
    comparison_id: UUID,
    position: Annotated[int, Path(ge=1, le=2_000_000)],
    status: PairStatus | None = None,
) -> schemas.PairInOrder:
    """The neighbours are the ones before and after it that have this status."""
    return schemas.PairInOrder.model_validate(
        comparisons.pair(work, comparison_id, position, status)
    )


@router.get(
    "/{comparison_id}/export.csv",
    summary="Export a comparison",
    response_class=StreamingResponse,
    responses=CSV,
)
def export_comparison(person: Viewer, work: Work, comparison_id: UUID) -> StreamingResponse:
    content = comparisons.export(work, comparison_id)
    return StreamingResponse(content, media_type="text/csv", headers=csv_file("comparison"))


@router.delete("/{comparison_id}", status_code=204, summary="Delete a comparison")
def delete_comparison(person: Reviewer, work: Work, comparison_id: UUID) -> None:
    """The documents stay."""
    comparisons.delete(work, comparison_id)
