"""Uploading documents, following them, and looking at their pages."""

from __future__ import annotations

from typing import Annotated
from urllib.parse import quote
from uuid import UUID

import structlog
from fastapi import APIRouter, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from docintel.api import schemas
from docintel.api.access import Admin, Reviewer, Viewer, Work
from docintel.db.types import DocumentStatus, ReviewStatus
from docintel.pipeline.errors import DocumentError
from docintel.runtime import Runtime
from docintel.services import documents, invoices, library, reviews
from docintel.services.errors import Invalid

log = structlog.get_logger(__name__)

router = APIRouter(prefix="/v1/documents", tags=["Documents"])

UPLOAD = ("POST", "/v1/documents")
_FORM = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["files"],
                    "properties": {
                        "files": {
                            "type": "array",
                            "items": {
                                "type": "string",
                                "contentMediaType": "application/octet-stream",
                            },
                        }
                    },
                }
            }
        },
    }
}


@router.post("", status_code=202, summary="Upload documents", openapi_extra=_FORM)
async def upload_documents(
    person: Reviewer, request: Request, work: Work, force: bool = False
) -> schemas.Uploads:
    """Every file gets an answer of its own, so one bad file does not stop the others.

    A file that was uploaded before is not processed twice, unless ``force`` is set.
    """
    # The form is only read here, after the checks above, so that a stranger can't make
    # the server store anything.
    most = work.settings.max_files_per_upload
    try:
        form = await request.form(max_files=most, max_fields=10)
    except HTTPException as error:
        if error.status_code != 400:
            raise
        raise Invalid("invalid_upload", str(error.detail), "files") from None
    try:
        files = [part for part in form.getlist("files") if isinstance(part, UploadFile)]
        if not files:
            raise Invalid("invalid_upload", "Send at least one file.", "files")
        results = [
            await run_in_threadpool(_accept, work, file, person.user_id, force) for file in files
        ]
        return schemas.Uploads(results=results)
    finally:
        await form.close()


def _accept(
    work: Runtime, file: UploadFile, user_id: UUID | None, force: bool
) -> schemas.UploadResult:
    name = documents.clean_name(file.filename or "")
    try:
        upload = documents.accept(work, name, file.file, user_id=user_id, force=force)
    except DocumentError as error:
        problem = schemas.FileError(code=error.code, message=error.message)
        return schemas.UploadResult(filename=name, status="rejected", error=problem)
    except Exception:
        log.exception("upload_failed", filename=name)
        problem = schemas.FileError(
            code="internal_error", message="This file could not be stored. Try it again."
        )
        return schemas.UploadResult(filename=name, status="rejected", error=problem)
    return schemas.UploadResult(
        filename=name,
        status="duplicate" if upload.duplicate else "accepted",
        document_id=upload.document_id,
    )


@router.get("", summary="List documents")
def list_documents(
    person: Viewer,
    work: Work,
    status: Annotated[list[DocumentStatus] | None, Query()] = None,
    filename: Annotated[str | None, Query(max_length=200)] = None,
    before: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> schemas.Documents:
    """Newest first."""
    found = library.documents(
        work, statuses=status or (), filename=filename, before=before, limit=limit
    )
    return schemas.Documents(
        items=[schemas.Document.of(one) for one in found.items],
        next=found.items[-1].document.id if found.more else None,
    )


@router.get("/{document_id}", summary="Get a document and its progress")
def get_document(person: Viewer, work: Work, document_id: UUID) -> schemas.DocumentDetail:
    return schemas.DocumentDetail.of(library.document(work, document_id))


@router.delete("/{document_id}", status_code=204, summary="Delete a document")
def delete_document(person: Admin, work: Work, document_id: UUID) -> None:
    """Removes the file and everything that was read from it. This can't be undone."""
    documents.delete(work, document_id)


@router.post("/{document_id}/reprocess", status_code=202, summary="Process a document again")
def reprocess_document(
    person: Reviewer, work: Work, document_id: UUID, again: schemas.Again
) -> schemas.DocumentDetail:
    """Only what has failed, or everything from the start."""
    documents.reprocess(
        work,
        document_id,
        again.scope,
        user_id=person.user_id,
        discard_reviews=again.discard_reviews,
    )
    return schemas.DocumentDetail.of(library.document(work, document_id))


@router.post(
    "/{document_id}/issues/{issue_id}/dismiss",
    status_code=204,
    summary="Accept a problem with the document",
)
def dismiss_issue(person: Reviewer, work: Work, document_id: UUID, issue_id: UUID) -> None:
    """For example a page that nobody can read. Problems with an invoice are corrected instead."""
    reviews.dismiss(work, document_id, issue_id, user_id=person.user_id)


@router.post("/{document_id}/copies", summary="Set all copies aside, or reopen them")
def decide_copies(
    person: Reviewer, work: Work, document_id: UUID, about: schemas.AboutCopies
) -> schemas.DocumentDetail:
    """Copies are invoices that an earlier document has as well.

    Set aside, they no longer wait for anybody. They still count when the document is
    compared with another one.
    """
    reviews.decide_copies(work, document_id, about.decision, user_id=person.user_id)
    return schemas.DocumentDetail.of(library.document(work, document_id))


@router.get("/{document_id}/events", summary="See what happened to a document")
def list_events(person: Viewer, work: Work, document_id: UUID) -> list[schemas.HistoryEvent]:
    """Oldest first."""
    return [
        schemas.HistoryEvent.of(event, user) for event, user in library.events(work, document_id)
    ]


# --- Invoices --------------------------------------------------------------------


@router.get("/{document_id}/records", summary="List the invoices in a document")
def list_records(
    person: Viewer,
    work: Work,
    document_id: UUID,
    status: ReviewStatus | None = None,
    page_from: Annotated[int | None, Query(ge=1)] = None,
    page_to: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> schemas.Records:
    """In the order of the document, all of them or only those on some of its pages."""
    found = invoices.of_document(
        work,
        document_id,
        status=status,
        page_from=page_from,
        page_to=page_to,
        limit=limit,
        offset=offset,
    )
    return schemas.Records.model_validate(found)


@router.post("/{document_id}/records", status_code=201, summary="Add an invoice by hand")
def add_record(
    person: Reviewer, work: Work, document_id: UUID, pages: schemas.ByHand, response: Response
) -> schemas.RecordDetail:
    """Creates an empty invoice, for pages where none was found or beside one that was."""
    record_id = reviews.add_by_hand(
        work,
        document_id,
        first_page=pages.first_page,
        last_page=pages.last_page,
        user_id=person.user_id,
    )
    full = schemas.RecordDetail.of(invoices.get(work, record_id))
    response.headers["ETag"] = f'"{full.version}"'
    return full


# --- Pages and the file ------------------------------------------------------------


@router.get("/{document_id}/pages", summary="List the pages of a document")
def list_pages(person: Viewer, work: Work, document_id: UUID) -> list[schemas.PageSummary]:
    """Only pages that were read already, so there can be fewer than the document has."""
    return [schemas.PageSummary.model_validate(page) for page in library.pages(work, document_id)]


@router.get("/{document_id}/pages/{number}", summary="Get the words on a page")
def get_page(person: Viewer, work: Work, document_id: UUID, number: int) -> schemas.PageContent:
    return schemas.PageContent.of(library.page(work, document_id, number))


@router.get(
    "/{document_id}/pages/{number}/image",
    summary="Get a picture of a page",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}, "description": "The page, upright."}},
)
def get_page_image(
    person: Viewer,
    work: Work,
    request: Request,
    document_id: UUID,
    number: int,
    width: Annotated[int, Query(ge=50, le=2400)] = 1200,
) -> Response:
    """The boxes of words and evidence refer to this picture."""
    image = library.page_image(work, document_id, number, width)
    headers = {"ETag": f'"{image.tag}"', "Cache-Control": "private, max-age=3600"}
    if headers["ETag"] in request.headers.get("if-none-match", ""):
        return Response(status_code=304, headers=headers)
    return Response(image.draw(work), media_type="image/jpeg", headers=headers)


@router.get(
    "/{document_id}/file",
    summary="Download the original file",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "The file."}},
)
def download_file(person: Viewer, work: Work, document_id: UUID) -> StreamingResponse:
    document, content = library.original(work, document_id)
    plain = document.filename.encode("ascii", "replace").decode().replace('"', "'")
    names = f"filename=\"{plain}\"; filename*=UTF-8''{quote(document.filename, safe='')}"
    headers = {
        "Content-Disposition": f"attachment; {names}",
        "Content-Length": str(document.size_bytes),
    }
    return StreamingResponse(content, media_type=document.media_type, headers=headers)
