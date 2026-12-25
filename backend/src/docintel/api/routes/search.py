"""Finding invoices and pages."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from docintel.api import schemas
from docintel.api.access import Viewer, Work
from docintel.services import search

router = APIRouter(prefix="/v1/search", tags=["Search"])


@router.get("", summary="Search invoices and pages")
def search_documents(
    person: Viewer, work: Work, query: Annotated[schemas.Query, Query()]
) -> schemas.Hits:
    """By number or amount, by words, and by meaning.

    Exact numbers, amounts and names of suppliers come first. Without ``q``, this lists the
    invoices that pass the filters, newest upload first.
    """
    found = search.search(work, query.q, query.chosen(), limit=query.limit, offset=query.offset)
    return schemas.Hits.model_validate(found)
