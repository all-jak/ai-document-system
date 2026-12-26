"""What requests and answers look like.

Amounts are strings such as "1234.50", because a JSON number can't hold every decimal.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    WithJsonSchema,
)

from docintel.db.models import (
    DocumentPage,
    Event,
    Job,
    Reconciliation,
    ReconciliationPair,
    ValidationIssue,
)
from docintel.db.types import (
    DocumentStatus,
    EventLevel,
    JobKind,
    JobStatus,
    ReviewStatus,
    Role,
)
from docintel.domain.invoice import SCALAR_FIELDS, DocumentType, Evidence, FieldStatus
from docintel.domain.reconcile import PairStatus
from docintel.domain.validation import Severity, plain_amount
from docintel.pipeline.files import FileKind
from docintel.pipeline.layout import Page, PageSource
from docintel.services import library, search
from docintel.services.invoices import Copy, Full
from docintel.services.records import to_invoice


def _plain_number(value: Decimal) -> str:
    return f"{value.normalize():f}"


Amount = Annotated[
    Decimal,
    PlainSerializer(plain_amount, return_type=str),
    WithJsonSchema({"type": "string", "examples": ["1234.50"]}),
]
Number = Annotated[
    Decimal,
    PlainSerializer(_plain_number, return_type=str),
    WithJsonSchema({"type": "string", "examples": ["2"]}),
]
"""A quantity or a percentage, without zeros that say nothing."""


class Answer(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Asked(BaseModel):
    """A mistyped name is an error, not something to ignore in silence."""

    model_config = ConfigDict(extra="forbid")


# --- People --------------------------------------------------------------------


class Credentials(Asked):
    email: Annotated[str, StringConstraints(max_length=320)]
    password: Annotated[str, StringConstraints(max_length=1000)]


class Me(Answer):
    name: str
    email: str | None
    """Empty for a key."""
    role: Role


class Options(Answer):
    """What the web app has to know about this installation."""

    max_upload_mb: int
    max_files_per_upload: int
    max_files_per_comparison: int
    """On each side."""
    extensions: list[str]
    currencies: list[str]


# --- Invoices --------------------------------------------------------------------


class Record(Answer):
    """An invoice, receipt, credit note or ledger row in short."""

    id: UUID
    document_id: UUID
    first_page: int
    last_page: int
    sheet: str | None
    """The name of the sheet, for invoices in a workbook."""
    row: int | None
    """The row it was read from, for entries of a list."""
    document_type: DocumentType
    invoice_number: str | None
    invoice_date: date | None
    supplier_name: str | None
    customer_name: str | None
    currency: str | None
    total: Amount | None
    review_status: ReviewStatus
    version: int


class RecordField(Answer):
    value: str | None
    status: FieldStatus
    confidence: float
    evidence: Evidence | None
    note: str | None


class Fields(Answer):
    invoice_number: RecordField
    invoice_date: RecordField
    supplier_name: RecordField
    customer_name: RecordField
    currency: RecordField
    subtotal: RecordField
    discount: RecordField
    shipping: RecordField
    tax: RecordField
    total: RecordField


class LineItem(Answer):
    description: str | None
    quantity: Number | None
    unit_price: Amount | None
    discount_rate: Number | None
    """In percent, as the tax rate is."""
    discount: Amount | None
    tax_rate: Number | None
    tax: Amount | None
    amount: Amount | None
    evidence: Evidence | None
    status: dict[str, FieldStatus]
    """Of the values that are unclear in print or were entered by a person, by column."""


class Related(Answer):
    record_id: UUID
    document_id: UUID
    filename: str
    page: int
    sheet: str | None
    row: int | None


class Issue(Answer):
    id: UUID
    code: str
    severity: Severity
    field: str | None
    message: str
    expected: str | None
    actual: str | None
    related: Related | None = None
    """The other copy of a duplicate."""
    dismissed: bool = False

    @classmethod
    def of(cls, issue: ValidationIssue, copy: Copy | None = None) -> Self:
        shown = cls.model_validate(issue)
        shown.related = Related.model_validate(copy) if copy else None
        shown.dismissed = issue.dismissed_at is not None
        return shown


class Origin(Answer):
    """The document an invoice comes from."""

    id: UUID
    filename: str
    kind: FileKind
    status: DocumentStatus
    page_count: int | None


class RecordDetail(Record):
    fields: Fields
    line_items: list[LineItem]
    issues: list[Issue]
    document: Origin
    model: str | None
    """The AI model that read it. None did if a person typed the invoice in."""
    reviewed_by: str | None
    reviewed_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, full: Full) -> Self:
        record = full.record
        invoice = to_invoice(record)
        fields = {
            name: RecordField(
                value=_as_text(field.value),
                status=field.status,
                confidence=field.confidence,
                evidence=field.evidence,
                note=field.note,
            )
            for name in SCALAR_FIELDS
            if (field := getattr(invoice, name))
        }
        copies = full.copies
        return cls(
            **Record.model_validate(record).model_dump(),
            fields=Fields(**fields),
            line_items=[LineItem.model_validate(item) for item in invoice.line_items],
            issues=[Issue.of(one, copies.get(one.related_record_id)) for one in record.issues],
            document=Origin.model_validate(full.document),
            model=record.model,
            reviewed_by=full.reviewed_by,
            reviewed_at=record.reviewed_at,
            created_at=record.created_at,
        )


def _as_text(value: str | date | Decimal | None) -> str | None:
    if isinstance(value, Decimal):
        return plain_amount(value)
    return value.isoformat() if isinstance(value, date) else value


class Records(Answer):
    items: list[Record]
    more: bool


# --- Corrections -----------------------------------------------------------------

Text = Annotated[str, StringConstraints(max_length=2000)]
Money = Annotated[Text, WithJsonSchema({"type": "string", "examples": ["1234.50"]})]
Day = Annotated[Text, WithJsonSchema({"type": "string", "format": "date"})]


class NewLine(Asked):
    description: Text | None = None
    quantity: Money | None = None
    unit_price: Money | None = None
    discount_rate: Money | None = None
    discount: Money | None = None
    tax_rate: Money | None = None
    tax: Money | None = None
    amount: Money | None = None
    was: int | None = Field(default=None, ge=0)
    """Which of the present lines this is, counted from 0. What is not sent of it stays as it
    is, and sending a value again confirms it. A new line has none."""


class Corrections(Asked):
    """Only the fields that are sent are changed, and ``null`` empties one."""

    document_type: DocumentType | None = None
    invoice_number: Text | None = None
    invoice_date: Day | None = None
    supplier_name: Text | None = None
    customer_name: Text | None = None
    currency: Text | None = None
    subtotal: Money | None = None
    discount: Money | None = None
    shipping: Money | None = None
    tax: Money | None = None
    total: Money | None = None
    line_items: list[NewLine] | None = None

    def changes(self) -> dict[str, Any]:
        changes = self.model_dump(exclude_unset=True)
        if "line_items" in changes:
            changes["line_items"] = changes["line_items"] or []
        return changes


class Decision(Asked):
    decision: Literal["approved", "rejected", "open"]


class AboutCopies(Asked):
    decision: Literal["rejected", "open"]


class ByHand(Asked):
    first_page: int
    last_page: int | None = None


class Change(Answer):
    """One value before and after. Line items change as a whole list, in which `was` tells
    the place that a line had before, counted from 0."""

    field: str
    old: Any
    new: Any


class Step(Answer):
    """What somebody did to an invoice, or what happened to it by itself for a reason."""

    at: datetime
    action: Literal["added", "corrected", "approved", "rejected", "open"]
    user: str | None
    """Empty if it was done with a key, or if the person has no account any more."""
    reason: str | None
    changes: list[Change]


class NextInvoice(Answer):
    record_id: UUID | None
    document_id: UUID | None
    waiting: int = Field(validation_alias="count")


# --- Documents -------------------------------------------------------------------


class Document(Answer):
    id: UUID
    filename: str
    kind: FileKind
    size_bytes: int
    status: DocumentStatus
    stage: JobKind | None
    """What is being done with it right now."""
    run: int
    page_count: int | None
    pages_done: int
    pages_failed: int
    invoices_expected: int | None
    invoices_done: int
    error_code: str | None
    error_message: str | None
    uploaded_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    indexed: bool
    """Whether all of its text can be searched already."""
    uploaded_by: str | None
    records: int
    waiting: int
    """How many of its invoices need a person."""
    first_record: Record | None

    @classmethod
    def of(cls, listed: library.Listed) -> Self:
        return cls(**_document(listed))


class Copies(Answer):
    """The invoices of a document that were received before, in an earlier one.

    The earlier document is only named if all of them are in the same one.
    """

    waiting: int
    set_aside: int
    document_id: UUID | None
    filename: str | None


class DocumentDetail(Document):
    issues: list[Issue]
    """Problems with the document as a whole, such as a page that can't be read."""
    copies: Copies

    @classmethod
    def of(cls, listed: library.Listed) -> Self:
        return cls(
            **_document(listed),
            issues=[Issue.of(one) for one in listed.issues],
            copies=Copies.model_validate(listed.copies),
        )


_OWN = set(Document.model_fields) - {
    "indexed",
    "uploaded_by",
    "records",
    "waiting",
    "first_record",
}


def _document(listed: library.Listed) -> dict[str, Any]:
    document = listed.document
    first = listed.first_record
    return {
        **{name: getattr(document, name) for name in _OWN},
        "indexed": document.indexed_at is not None,
        "uploaded_by": listed.uploaded_by,
        "records": listed.records,
        "waiting": listed.waiting,
        "first_record": Record.model_validate(first) if first else None,
    }


class Documents(Answer):
    items: list[Document]
    next: UUID | None
    """Send this as ``before`` to get the following ones."""


class FileError(Answer):
    code: str
    message: str


class UploadResult(Answer):
    filename: str
    status: Literal["accepted", "duplicate", "rejected"]
    document_id: UUID | None = None
    """The new document or, for a duplicate, the one that already has this file."""
    error: FileError | None = None


class Uploads(Answer):
    results: list[UploadResult]


class Again(Asked):
    scope: Literal["failed", "all"] = "failed"
    discard_reviews: bool = False
    """Needed to start over when people have already corrected or decided something."""


class PageSummary(Answer):
    number: int
    source: PageSource | None
    label: str | None
    """The name of the sheet."""
    first_row: int | None
    """The rows of the sheet on this page. A long sheet takes several pages."""
    last_row: int | None
    ocr_confidence: float | None
    warnings: list[str]
    hard_to_read: bool
    """A scan so poor that its words can't be relied on. They need a second look."""
    error_code: str | None
    error_message: str | None


type Placed = tuple[str, float, float, float, float]
"""A word and its box: left, top, right and bottom as fractions of the page."""


class PageContent(PageSummary):
    width: float | None
    height: float | None
    words: list[Placed]
    cells: list[tuple[str, str]]
    """Address and text of every cell, for sheets."""

    @classmethod
    def of(cls, page: DocumentPage) -> Self:
        words = Page.from_json(page.content).words if page.content else []
        is_sheet = page.source is PageSource.SHEET
        return cls(
            **PageSummary.model_validate(page).model_dump(),
            width=page.width,
            height=page.height,
            words=[] if is_sheet else [(w.text, w.x0, w.y0, w.x1, w.y1) for w in words],
            cells=[(word.cell, word.text) for word in words if word.cell] if is_sheet else [],
        )


class HistoryEvent(Answer):
    id: int
    run: int
    stage: str
    level: EventLevel
    message: str
    created_at: datetime
    user: str | None = None

    @classmethod
    def of(cls, event: Event, user: str | None) -> Self:
        shown = cls.model_validate(event)
        shown.user = user
        return shown


# --- Jobs and numbers ------------------------------------------------------------


class QueuedJob(Answer):
    id: UUID
    document_id: UUID
    filename: str
    document_kind: FileKind
    kind: JobKind
    first_page: int | None
    last_page: int | None
    part: int
    status: JobStatus
    attempt: int
    error_code: str | None
    error_message: str | None
    created_at: datetime
    available_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def of(cls, step: library.Step) -> Self:
        first, last = step.pages or (None, None)
        about = {"filename": step.filename, "document_kind": step.document_kind}
        stored = {name: getattr(step.job, name) for name in cls.model_fields if hasattr(Job, name)}
        return cls(**stored, **about, first_page=first, last_page=last)


class Jobs(Answer):
    items: list[QueuedJob]
    next: UUID | None


class LastDay(Answer):
    documents: int
    failed: int
    pages: int
    median_seconds: float | None


class Steps(Answer):
    """The jobs that run, wait or have failed."""

    running: int
    waiting: int
    failed: int
    files_with_failures: int
    longest_wait: float
    """Seconds since the first of the waiting jobs could have been started."""


class Stats(Answer):
    documents: dict[DocumentStatus, int]
    records: dict[ReviewStatus, int]
    steps: Steps
    last_day: LastDay


class TriedAgain(Answer):
    documents: int
    left: int
    """So many documents are left for the next time."""


# --- Search ----------------------------------------------------------------------

Code = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=3), AfterValidator(str.upper)
]


class Filters(Asked):
    currency: Code | None = None
    supplier: Annotated[str, StringConstraints(max_length=200)] | None = None
    date_from: date | None = None
    date_to: date | None = None
    total_min: Decimal | None = None
    total_max: Decimal | None = None
    status: ReviewStatus | None = None
    document_type: DocumentType | None = None

    def chosen(self) -> search.Filters:
        names = search.Filters.__dataclass_fields__
        return search.Filters(**{name: getattr(self, name) for name in names})


class Query(Filters):
    q: Annotated[str, StringConstraints(max_length=1000)] = ""
    """Words, a number, an amount, or a description of what was bought."""
    limit: Annotated[int, Field(ge=1, le=100)] = 25
    offset: Annotated[int, Field(ge=0, le=10_000)] = 0


class Piece(Answer):
    text: str
    match: bool


class Hit(Answer):
    """An invoice, or a page of a document that has none there."""

    document_id: UUID
    filename: str
    kind: FileKind
    page: int
    sheet: str | None
    row: int | None
    snippet: list[Piece]
    record_id: UUID | None
    document_type: DocumentType | None
    invoice_number: str | None
    invoice_date: date | None
    supplier_name: str | None
    customer_name: str | None
    total: Amount | None
    currency: str | None
    status: ReviewStatus | None


class Hits(Answer):
    hits: list[Hit]
    more: bool


# --- Comparisons -----------------------------------------------------------------

Chosen = Annotated[list[UUID], Field(min_length=1)]


class NewComparison(Asked):
    name: Annotated[str, StringConstraints(max_length=200)] = ""
    """Without one, it is called after its files."""
    left: Chosen
    right: Chosen


class Compared(Answer):
    id: UUID
    filename: str
    invoices: int


class Summary(Answer):
    matched: int
    mismatched: int
    left_only: int
    right_only: int
    left_total: dict[str, str]
    """By currency. Invoices that name none count in the one of the invoice they were compared
    with, or under "unknown". Totals that the other side does not have to name are left out."""
    right_total: dict[str, str]


class Comparison(Answer):
    id: UUID
    name: str
    summary: Summary
    created_at: datetime


class Comparisons(Answer):
    items: list[Comparison]
    more: bool


class ComparisonDetail(Comparison):
    left: list[Compared]
    right: list[Compared]
    outdated: bool
    """Whether something in these documents was corrected, read again or deleted since."""

    @classmethod
    def of(cls, report: Reconciliation, *, outdated: bool = False) -> Self:
        return cls(
            id=report.id,
            name=report.name,
            summary=Summary(**report.summary),
            created_at=report.created_at,
            left=[Compared(**one) for one in report.left_documents],
            right=[Compared(**one) for one in report.right_documents],
            outdated=outdated,
        )


class ComparedInvoice(Answer):
    """An invoice as it was at the time of the comparison.

    The amounts of a credit note are negative, whether it prints a minus or not.
    """

    record_id: UUID
    document_id: UUID
    filename: str
    page: int
    sheet: str | None = None
    row: int | None = None
    invoice_number: str | None
    invoice_date: date | None
    supplier_name: str | None
    customer_name: str | None
    currency: str | None
    subtotal: str | None
    tax: str | None
    total: str | None


class Difference(Answer):
    field: str
    left: str | None
    """Null if this side should name the value, but doesn't."""
    right: str | None
    delta: str | None
    """Right minus left, for amounts."""
    right_field: str | None = None
    """What it is called on the right side, for a line that stands in another place there."""


class Pair(Answer):
    position: int
    status: PairStatus
    matched_on: str | None
    left: ComparedInvoice | None
    right: ComparedInvoice | None
    differences: list[Difference]
    not_compared: list[str]
    """Fields that could not be compared, because at least one side does not have them."""

    @classmethod
    def of(cls, pair: ReconciliationPair) -> Self:
        return cls.model_validate(pair)


class Pairs(Answer):
    pairs: list[Pair]
    more: bool


class PairInOrder(Answer):
    pair: Pair
    number: int
    """Which one it is among those with the status that was asked for, counted from 1."""
    previous: int | None
    next: int | None
    """Positions of its neighbours."""
