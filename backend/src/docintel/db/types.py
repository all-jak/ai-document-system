"""Column types and value sets shared by the models."""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import Enum

EMBEDDING_SIZE = 384


class Role(StrEnum):
    VIEWER = "viewer"
    REVIEWER = "reviewer"
    ADMIN = "admin"


class DocumentStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    NEEDS_REVIEW = "needs_review"
    COMPLETED = "completed"
    FAILED = "failed"


class ReviewStatus(StrEnum):
    NEEDS_REVIEW = "needs_review"
    PASSED = "passed"
    """Every check passed, nobody had to look."""
    APPROVED = "approved"
    REJECTED = "rejected"
    """Set aside by a person, for example a duplicate."""


class JobKind(StrEnum):
    """The stages of processing, in order."""

    INSPECT = "inspect"
    READ = "read"
    SPLIT = "split"
    EXTRACT = "extract"
    FINISH = "finish"
    INDEX = "index"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"
    """Overtaken by a later run of the same document."""


class EventLevel(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class ChunkKind(StrEnum):
    PAGE = "page"
    """A piece of a page."""
    RECORD = "record"
    """An invoice in one sentence, to find by its words."""
    TOPIC = "topic"
    """One thing that was bought, to find by its meaning."""


def one_of(values: type[StrEnum], name: str) -> Enum:
    """A text column that only accepts the values of an enumeration."""
    return Enum(
        values,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=32,
        values_callable=lambda members: [member.value for member in members],
    )
