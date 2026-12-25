"""Pages as they are stored."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from docintel.db.models import DocumentPage
from docintel.domain.validation import listing
from docintel.pipeline.layout import Page


def read_page(page: Page, document_id: UUID, duration_ms: int) -> DocumentPage:
    return DocumentPage(
        document_id=document_id,
        number=page.number,
        source=page.source,
        label=page.label,
        first_row=page.first_row,
        last_row=page.last_row,
        width=page.width,
        height=page.height,
        turn=page.turn,
        skew=page.skew,
        ocr_confidence=page.ocr_confidence,
        warnings=list(page.warnings),
        text=page.text,
        content=page.to_json(),
        starts_invoice=None if page.text else False,
        duration_ms=duration_ms,
    )


def failed_page(number: int, document_id: UUID, code: str, message: str) -> DocumentPage:
    return DocumentPage(
        document_id=document_id, number=number, error_code=code, error_message=message
    )


def load(session: Session, document_id: UUID, numbers: Sequence[int]) -> list[Page]:
    """The readable ones among these pages, in order."""
    contents = session.scalars(
        select(DocumentPage.content)
        .where(
            DocumentPage.document_id == document_id,
            DocumentPage.number.in_(numbers),
            DocumentPage.error_code.is_(None),
        )
        .order_by(DocumentPage.number)
    )
    return [Page.from_json(content) for content in contents if content]


def groups(session: Session, document_id: UUID) -> list[list[int]]:
    """The readable pages of each invoice, as far as it is known where they start."""
    stored = session.execute(
        select(DocumentPage.number, DocumentPage.starts_invoice)
        .where(DocumentPage.document_id == document_id, DocumentPage.error_code.is_(None))
        .order_by(DocumentPage.number)
    )
    found: list[list[int]] = []
    goes_on = False
    for number, starts in stored:
        if starts:
            found.append([number])
        elif starts is False and goes_on:
            found[-1].append(number)
        # Behind a page that nobody knows about, it isn't known either what goes on.
        goes_on = starts or (starts is False and goes_on)
    return found


def sheets_named(names: Sequence[str]) -> str:
    return f"sheet {names[0]}" if len(names) == 1 else f"the sheets {listing(names)}"


def in_words(numbers: Sequence[int]) -> str:
    """Page numbers as people write them: "2, 5–7 and 9"."""
    ranges: list[list[int]] = []
    for number in sorted(numbers):
        if ranges and number == ranges[-1][-1] + 1:
            ranges[-1].append(number)
        else:
            ranges.append([number])
    parts = [str(r[0]) if len(r) == 1 else f"{r[0]}–{r[-1]}" for r in ranges]
    if len(parts) > 8:
        parts = [*parts[:7], f"{len(parts) - 7} more"]
    return " and ".join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 1 else "".join(parts)
