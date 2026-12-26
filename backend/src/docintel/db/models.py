"""The database schema."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    MetaData,
    Numeric,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from docintel.db.types import (
    EMBEDDING_SIZE,
    ChunkKind,
    DocumentStatus,
    EventLevel,
    JobKind,
    JobStatus,
    ReviewStatus,
    Role,
    one_of,
)
from docintel.domain.invoice import DocumentType
from docintel.domain.reconcile import PairStatus
from docintel.domain.validation import Severity
from docintel.pipeline.files import FileKind
from docintel.pipeline.layout import PageSource, is_hard_to_read

type Json = dict[str, Any]


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {  # noqa: RUF012
        str: Text,
        datetime: DateTime(timezone=True),
        date: Date,
        Decimal: Numeric(18, 4),
        uuid.UUID: Uuid,
        Json: JSONB,
        list[Any]: JSONB,
    }


def _id() -> Mapped[uuid.UUID]:
    """Version 7 ids sort by creation time, so new rows sit together in the index."""
    return mapped_column(primary_key=True, default=uuid.uuid7)


def _now() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


# --- People and systems ------------------------------------------------------


class User(Base):
    __tablename__ = "users"
    __table_args__ = (Index("uq_users_email", text("lower(email)"), unique=True),)

    id: Mapped[uuid.UUID] = _id()
    email: Mapped[str]
    name: Mapped[str]
    role: Mapped[Role] = mapped_column(one_of(Role, "role"))
    password_hash: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    created_at: Mapped[datetime] = _now()


class UserSession(Base):
    """A signed-in browser. Only a hash of its token is stored."""

    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(index=True)

    user: Mapped[User] = relationship()


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str]
    prefix: Mapped[str]
    """The first characters, so a key can be recognised in a list."""
    key_hash: Mapped[str] = mapped_column(unique=True)
    role: Mapped[Role] = mapped_column(one_of(Role, "role"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _now()
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


# --- Documents and what was read from them -----------------------------------


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        Index("ix_documents_status_id", "status", "id"),
        CheckConstraint("size_bytes >= 0", name="size"),
    )

    id: Mapped[uuid.UUID] = _id()
    filename: Mapped[str]
    kind: Mapped[FileKind] = mapped_column(one_of(FileKind, "kind"))
    media_type: Mapped[str]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(index=True)
    storage_key: Mapped[str]
    status: Mapped[DocumentStatus] = mapped_column(
        one_of(DocumentStatus, "status"),
        default=DocumentStatus.QUEUED,
        server_default=DocumentStatus.QUEUED,
    )
    run: Mapped[int] = mapped_column(default=1, server_default="1")
    """Goes up with every reprocessing. Jobs of earlier runs are ignored."""
    stage: Mapped[JobKind | None] = mapped_column(one_of(JobKind, "stage"))
    """What is happening to the document right now."""
    page_count: Mapped[int | None]
    pages_done: Mapped[int] = mapped_column(default=0, server_default="0")
    """Pages that were read, whether or not that worked."""
    pages_failed: Mapped[int] = mapped_column(default=0, server_default="0")
    invoices_expected: Mapped[int | None]
    invoices_done: Mapped[int] = mapped_column(default=0, server_default="0")
    error_code: Mapped[str | None]
    error_message: Mapped[str | None]
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    uploaded_at: Mapped[datetime] = _now()
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    indexed_at: Mapped[datetime | None]

    records: Mapped[list[Record]] = relationship(
        back_populates="document", order_by="Record.position", passive_deletes=True
    )


class DocumentPage(Base):
    __tablename__ = "pages"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    number: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[PageSource | None] = mapped_column(one_of(PageSource, "source"))
    label: Mapped[str | None]
    """The name of the sheet. A CSV file has none."""
    first_row: Mapped[int | None]
    """The rows of the sheet on this page. A long sheet takes several pages."""
    last_row: Mapped[int | None]
    width: Mapped[float | None]
    height: Mapped[float | None]
    turn: Mapped[int] = mapped_column(default=0, server_default="0")
    skew: Mapped[float] = mapped_column(default=0.0, server_default="0")
    ocr_confidence: Mapped[float | None]
    warnings: Mapped[list[Any]] = mapped_column(default=list, server_default=text("'[]'::jsonb"))
    text: Mapped[str] = mapped_column(default="", server_default="")
    content: Mapped[Json | None]
    """Every word with its position, as the readers produced it."""
    starts_invoice: Mapped[bool | None]
    """Whether an invoice starts here, as the AI model sees it. Empty until it was asked."""
    sheet_plan: Mapped[Json | None]
    """On the first page of a sheet: what its rows and columns hold, as the AI model sees it."""
    invoice_part: Mapped[Json | None]
    """On the first page of a part of a long invoice: what the AI model read there. Empty again
    once the whole invoice is stored."""
    error_code: Mapped[str | None]
    error_message: Mapped[str | None]
    duration_ms: Mapped[int | None]
    read_at: Mapped[datetime] = _now()

    @property
    def hard_to_read(self) -> bool:
        return is_hard_to_read(self.ocr_confidence, self.warnings)


class Record(Base):
    """One invoice, receipt, credit note or ledger row found in a document."""

    __tablename__ = "records"
    __table_args__ = (
        UniqueConstraint("document_id", "position"),
        Index("ix_records_document_id_first_page", "document_id", "first_page"),
        Index("ix_records_review_status", "review_status", "document_id", "position"),
        Index("ix_records_total_invoice_date", "total", "invoice_date"),
    )

    id: Mapped[uuid.UUID] = _id()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    position: Mapped[int]
    """Puts records in document order: the first page of a printed invoice, or in a workbook
    the row, counted through all sheets. Neither changes when a file is read again. What is
    typed in for a workbook, or for a page that has an invoice already, comes after them."""
    first_page: Mapped[int]
    last_page: Mapped[int]
    sheet: Mapped[str | None]
    """The name of the sheet, for invoices in a workbook."""
    row: Mapped[int | None]
    """The row it was read from, for entries of a list, counted from 1 as spreadsheets do."""
    document_type: Mapped[DocumentType] = mapped_column(one_of(DocumentType, "document_type"))
    fields: Mapped[Json]
    """Value, status, confidence and evidence of every field."""

    # The values again, typed, for filtering and matching.
    invoice_number: Mapped[str | None]
    number_key: Mapped[str | None] = mapped_column(index=True)
    invoice_date: Mapped[date | None] = mapped_column(index=True)
    supplier_name: Mapped[str | None]
    supplier_key: Mapped[str | None] = mapped_column(index=True)
    """The name without case, accents and legal form, for searching and filtering."""
    customer_name: Mapped[str | None]
    currency: Mapped[str | None]
    subtotal: Mapped[Decimal | None]
    tax: Mapped[Decimal | None]
    total: Mapped[Decimal | None]

    model: Mapped[str | None]
    """The AI model that read it. None did if a person typed the invoice in."""
    review_status: Mapped[ReviewStatus] = mapped_column(
        one_of(ReviewStatus, "review_status"),
        default=ReviewStatus.NEEDS_REVIEW,
        server_default=ReviewStatus.NEEDS_REVIEW,
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None]
    version: Mapped[int] = mapped_column(default=1, server_default="1")
    """Goes up with every change, so two people can't overwrite each other."""
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    document: Mapped[Document] = relationship(back_populates="records")
    lines: Mapped[list[RecordLine]] = relationship(
        order_by="RecordLine.position", cascade="all, delete-orphan", passive_deletes=True
    )
    issues: Mapped[list[ValidationIssue]] = relationship(
        order_by="ValidationIssue.id",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="ValidationIssue.record_id",
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class RecordLine(Base):
    __tablename__ = "line_items"

    record_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("records.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    description: Mapped[str | None]
    quantity: Mapped[Decimal | None]
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    discount_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    discount: Mapped[Decimal | None]
    tax_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    tax: Mapped[Decimal | None]
    amount: Mapped[Decimal | None]
    evidence: Mapped[Json | None]
    status: Mapped[Json] = mapped_column(default=dict, server_default=text("'{}'::jsonb"))
    """Of the values that are unclear in print or were entered by a person, by column."""
    note: Mapped[str | None]
    """Why some of it may be wrong."""


class ValidationIssue(Base):
    """A problem with a record or, when ``record_id`` is empty, with the whole document."""

    __tablename__ = "validation_issues"
    __table_args__ = (
        Index(
            "ix_validation_issues_orphaned",
            "record_id",
            postgresql_where="related_record_id IS NULL"
            " AND code IN ('duplicate_invoice', 'possible_duplicate')",
        ),
    )

    id: Mapped[uuid.UUID] = _id()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    record_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("records.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str] = mapped_column(index=True)
    severity: Mapped[Severity] = mapped_column(one_of(Severity, "severity"))
    field: Mapped[str | None]
    message: Mapped[str]
    expected: Mapped[str | None]
    actual: Mapped[str | None]
    related_record_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("records.id", ondelete="SET NULL"), index=True
    )
    """The other copy of a duplicate. Without it, the record has to be checked again."""
    created_at: Mapped[datetime] = _now()
    dismissed_at: Mapped[datetime | None]
    """When a person decided that a problem with the whole document can stay as it is."""
    dismissed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class Correction(Base):
    """What a person changed. Rows are only ever added."""

    __tablename__ = "corrections"

    id: Mapped[uuid.UUID] = _id()
    record_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("records.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    field: Mapped[str]
    old_value: Mapped[Any | None] = mapped_column(JSONB)
    new_value: Mapped[Any | None] = mapped_column(JSONB)
    record_version: Mapped[int]
    created_at: Mapped[datetime] = _now()

    user: Mapped[User | None] = relationship()


# --- Processing --------------------------------------------------------------


class Job(Base):
    """One step of processing. The queue only carries the id of a row in this table."""

    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("document_id", "run", "kind", "part"),
        Index(
            "ix_jobs_not_done",
            "status",
            "available_at",
            postgresql_where="status IN ('queued', 'running', 'failed')",
        ),
    )

    id: Mapped[uuid.UUID] = _id()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    run: Mapped[int]
    kind: Mapped[JobKind] = mapped_column(one_of(JobKind, "kind"))
    part: Mapped[int] = mapped_column(default=1, server_default="1")
    payload: Mapped[Json] = mapped_column(default=dict, server_default=text("'{}'::jsonb"))
    status: Mapped[JobStatus] = mapped_column(
        one_of(JobStatus, "status"), default=JobStatus.QUEUED, server_default=JobStatus.QUEUED
    )
    priority: Mapped[int] = mapped_column(default=0, server_default="0")
    """0 goes first. Large documents wait behind small ones."""
    attempt: Mapped[int] = mapped_column(default=0, server_default="0")
    failures: Mapped[int] = mapped_column(default=0, server_default="0")
    """Attempts that failed since the job last got on. After too many of them it is given up."""
    available_at: Mapped[datetime] = _now()
    """A retry waits until this time."""
    dispatched_at: Mapped[datetime | None]
    """When the id was last put on the queue."""
    started_at: Mapped[datetime | None]
    heartbeat_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    error_code: Mapped[str | None]
    error_message: Mapped[str | None]
    created_at: Mapped[datetime] = _now()


class DeletedFile(Base):
    """The file of a deleted document, until it has left the storage as well.

    Usually there are none. If the storage doesn't answer, the nightly clean-up tries again.
    """

    __tablename__ = "deleted_files"

    storage_key: Mapped[str] = mapped_column(primary_key=True)
    deleted_at: Mapped[datetime] = _now()


class Event(Base):
    """The processing history shown to people. Rows are only ever added."""

    __tablename__ = "events"
    __table_args__ = (Index("ix_events_document_id_id", "document_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    run: Mapped[int]
    stage: Mapped[str]
    level: Mapped[EventLevel] = mapped_column(
        one_of(EventLevel, "level"), default=EventLevel.INFO, server_default=EventLevel.INFO
    )
    message: Mapped[str]
    details: Mapped[Json] = mapped_column(default=dict, server_default=text("'{}'::jsonb"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()


# --- Search ------------------------------------------------------------------


class Chunk(Base):
    """A searchable piece of text: part of a page, a record in one sentence, or one thing
    that was bought."""

    __tablename__ = "chunks"
    __table_args__ = (
        Index("ix_chunks_words", "words", postgresql_using="gin"),
        Index("ix_chunks_meaning_id_id", "meaning_id", "id"),
    )

    id: Mapped[uuid.UUID] = _id()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    record_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("records.id", ondelete="CASCADE"), index=True
    )
    """The invoice it tells about, or for part of a page the one that is on it."""
    kind: Mapped[ChunkKind] = mapped_column(one_of(ChunkKind, "kind"))
    page: Mapped[int]
    text: Mapped[str]
    words: Mapped[str] = mapped_column(TSVECTOR)
    meaning_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("meanings.id"))
    """Empty for texts that are found by their words only."""


class Meaning(Base):
    """What a text means, as a vector.

    Every text is here once, however many invoices have it. An index in which the same few
    vectors stand thousands of times leads from one copy to the next, and the way to the
    rare ones is lost.
    """

    __tablename__ = "meanings"
    __table_args__ = (
        UniqueConstraint("kind", "digest"),
        Index(
            "ix_meanings_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 24, "ef_construction": 128},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = _id()
    kind: Mapped[ChunkKind] = mapped_column(one_of(ChunkKind, "kind"))
    digest: Mapped[str]
    """Of the text and the name of the model that has looked at it."""
    embedding: Mapped[Any] = mapped_column(VECTOR(EMBEDDING_SIZE))
    created_at: Mapped[datetime] = _now()


# --- Cross-verification ------------------------------------------------------


class Reconciliation(Base):
    """A comparison of two sets of documents."""

    __tablename__ = "reconciliations"

    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str]
    left_documents: Mapped[list[Any]]
    right_documents: Mapped[list[Any]]
    """Ids and file names as they were at the time of the comparison."""
    summary: Mapped[Json]
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _now()


class ReconciliationPair(Base):
    __tablename__ = "reconciliation_pairs"
    __table_args__ = (
        ForeignKeyConstraint(["reconciliation_id"], ["reconciliations.id"], ondelete="CASCADE"),
        Index("ix_reconciliation_pairs_status", "reconciliation_id", "status", "position"),
    )

    reconciliation_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[PairStatus] = mapped_column(one_of(PairStatus, "status"))
    matched_on: Mapped[str | None]
    left: Mapped[Json | None]
    right: Mapped[Json | None]
    """Copies of both sides, so the report stays true after later corrections."""
    differences: Mapped[list[Any]]
    not_compared: Mapped[list[Any]]
