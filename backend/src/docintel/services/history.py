"""The processing history of a document, as shown to people."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from docintel.db.models import Document, Event
from docintel.db.types import EventLevel


def note(
    session: Session,
    document: Document,
    stage: str,
    message: str,
    *,
    level: EventLevel = EventLevel.INFO,
    user_id: UUID | None = None,
    **details: Any,
) -> None:
    session.add(
        Event(
            document_id=document.id,
            run=document.run,
            stage=stage,
            level=level,
            message=message,
            details=details,
            user_id=user_id,
        )
    )


def count(number: int, one: str, many: str | None = None) -> str:
    """``count(2, "page")`` is "2 pages"."""
    return f"{number:,} {one if number == 1 else many or one + 's'}"
