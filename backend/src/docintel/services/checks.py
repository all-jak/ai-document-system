"""Applying the validation rules to stored records.

A duplicate is always reported on the copy that was uploaded later, no matter which
of the two was processed first. When the earlier copy turns up second, the later
one is checked again.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Collection, Iterator, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from itertools import batched
from uuid import UUID

from sqlalchemy import ColumnElement, and_, case, delete, func, or_, select, tuple_, union
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, aliased, load_only, selectinload

from docintel.db.models import (
    Correction,
    Document,
    DocumentPage,
    Job,
    Record,
    ValidationIssue,
)
from docintel.db.types import DocumentStatus, JobKind, JobStatus, ReviewStatus
from docintel.domain.invoice import DocumentType
from docintel.domain.validation import Issue, KnownInvoice, Severity, needs_review, validate
from docintel.pipeline.layout import is_hard_to_read
from docintel.processing.planning import WORKBOOKS
from docintel.services.history import count
from docintel.services.pages import groups, in_words, sheets_named
from docintel.services.records import place, to_invoice, worked_on

_LOCK = 0x_D0C1_1E57
_BATCH = 500
DUPLICATES = ("duplicate_invoice", "possible_duplicate")
_DECIDED = (ReviewStatus.APPROVED, ReviewStatus.REJECTED)


def lock(session: Session) -> None:
    """Let one transaction at a time compare records of different documents.

    Take it before locking a document, never after, or two transactions can end up
    waiting for each other.
    """
    session.execute(select(func.pg_advisory_xact_lock(_LOCK)))


def check_document(session: Session, document: Document) -> None:
    """Check everything in a document, and the later copies of what it contains."""
    has_records = check_records(session, document)
    _check_as_a_whole(session, document, has_records=has_records)


def check_records(session: Session, document: Document) -> bool:
    """Check what was found in a document, if anything, and the later copies of it."""
    own = session.scalars(
        select(Record.id).where(Record.document_id == document.id).order_by(Record.position)
    ).all()
    check(session, own)
    in_other_files = _mine.document_id > document.id
    recheck(session, _after(session, _other.document_id == document.id, in_other_files))
    recheck_orphans(session)
    return bool(own)


def check(session: Session, record_ids: Collection[UUID]) -> None:
    """Validate records and replace their issues. A person's decision is left alone."""
    today = datetime.now(UTC).date()
    for batch in batched(record_ids, _BATCH):
        records = session.scalars(
            select(Record).where(Record.id.in_(batch)).options(selectinload(Record.lines))
        ).all()
        earlier = _Earlier(session, records)
        session.execute(delete(ValidationIssue).where(ValidationIssue.record_id.in_(batch)))
        for record in records:
            issues = validate(to_invoice(record), earlier.than(record), today=today)
            session.add_all(_row(issue, record.document_id, record.id) for issue in issues)
            if record.review_status not in _DECIDED:
                record.review_status = (
                    ReviewStatus.NEEDS_REVIEW if needs_review(issues) else ReviewStatus.PASSED
                )
        session.flush()


def recheck(session: Session, record_ids: Collection[UUID]) -> None:
    """Check records of other documents again, and update the status of those documents."""
    if not record_ids:
        return
    check(session, record_ids)
    documents = select(Record.document_id).where(Record.id.in_(record_ids))
    query = select(Document).where(Document.id.in_(documents)).order_by(Document.id)
    for document in session.scalars(query.with_for_update()):
        settle(session, document)


def recheck_orphans(session: Session) -> None:
    """Check records again whose earlier copy has been deleted."""
    orphans = select(ValidationIssue.record_id).where(
        ValidationIssue.related_record_id.is_(None), ValidationIssue.code.in_(DUPLICATES)
    )
    recheck(session, {record_id for record_id in session.scalars(orphans) if record_id})


def reported_beside(session: Session, record_ids: Collection[UUID]) -> set[UUID]:
    """Records that were reported as duplicates of one of these."""
    same = ValidationIssue.related_record_id.in_(record_ids)
    found = session.scalars(select(ValidationIssue.record_id).where(same))
    return {other for other in found if other}


def settle(session: Session, document: Document, *, finishing: bool = False) -> None:
    """Work out the status of a document from its records and open problems."""
    if not finishing and document.status not in (
        DocumentStatus.NEEDS_REVIEW,
        DocumentStatus.COMPLETED,
    ):
        return
    waiting = select(Record.id).where(
        Record.document_id == document.id, Record.review_status == ReviewStatus.NEEDS_REVIEW
    )
    problems = select(ValidationIssue.id).where(
        ValidationIssue.document_id == document.id,
        ValidationIssue.record_id.is_(None),
        ValidationIssue.severity != Severity.INFO,
        ValidationIssue.dismissed_at.is_(None),
    )
    session.flush()
    unsettled = session.scalar(select(or_(waiting.exists(), problems.exists())))
    document.status = DocumentStatus.NEEDS_REVIEW if unsettled else DocumentStatus.COMPLETED


def has_printed_records(session: Session, document_id: UUID) -> bool:
    """Whether anything in the document can be a copy of something in another one."""
    printed = select(Record.id).where(
        Record.document_id == document_id, Record.document_type != DocumentType.LEDGER_ENTRY
    )
    return session.scalar(printed.limit(1)) is not None


def _row(issue: Issue, document_id: UUID, record_id: UUID | None) -> ValidationIssue:
    return ValidationIssue(
        document_id=document_id,
        record_id=record_id,
        code=issue.code,
        severity=issue.severity,
        field=issue.field,
        message=issue.message,
        expected=issue.expected,
        actual=issue.actual,
        related_record_id=UUID(issue.related_record_id) if issue.related_record_id else None,
    )


# --- Copies ------------------------------------------------------------------

_mine = aliased(Record)
_other = aliased(Record)
_MINE_IS_LATER = tuple_(_other.document_id, _other.position) < tuple_(
    _mine.document_id, _mine.position
)
_COMPARABLE = and_(
    _other.review_status != ReviewStatus.REJECTED,
    or_(
        # The same number twice in one ledger is a mistake. In a ledger and on an
        # invoice it is what one hopes for.
        and_(
            _mine.document_type == DocumentType.LEDGER_ENTRY,
            _other.document_type == DocumentType.LEDGER_ENTRY,
            _mine.document_id == _other.document_id,
        ),
        and_(
            _mine.document_type != DocumentType.LEDGER_ENTRY,
            _other.document_type != DocumentType.LEDGER_ENTRY,
        ),
    ),
)
_SAME = (
    _mine.number_key == _other.number_key,
    and_(_mine.total == _other.total, _mine.invoice_date == _other.invoice_date),
)


COPIES = (
    select(
        _mine.id.label("record_id"),
        _mine.document_id.label("document_id"),
        _other.document_id.label("found_in"),
    )
    .join(ValidationIssue, ValidationIssue.record_id == _mine.id)
    .join(_other, _other.id == ValidationIssue.related_record_id)
    .where(ValidationIssue.code == "duplicate_invoice", _mine.document_id != _other.document_id)
    .subquery("copies")
)
"""Invoices that an earlier file has as well, with their own document and that other one."""


def later_copies(session: Session, record_ids: Collection[UUID]) -> set[UUID]:
    """Records that may be copies of these, further down in their file or in later files."""
    return _after(session, _other.id.in_(record_ids))


def _after(session: Session, *of: ColumnElement[bool]) -> set[UUID]:
    pairs = [
        select(_mine.id).join(_other, same).where(*of, _MINE_IS_LATER, _COMPARABLE)
        for same in _SAME
    ]
    return set(session.execute(union(*pairs)).scalars())


type _Place = tuple[UUID, int]
type _Shared = tuple[UUID | None, str] | tuple[UUID | None, Decimal, date]


class _Earlier:
    """What comes before some records and may be the same invoices.

    Of all that agree in everything that gets compared, only the first is kept, as it is the
    one to be named. A list with the same number in every row takes no longer than others.
    """

    def __init__(self, session: Session, records: Sequence[Record]) -> None:
        self._found: defaultdict[_Shared, list[tuple[_Place, KnownInvoice]]] = defaultdict(list)
        shared = {key for record in records for key in _shared(record)}
        numbers = {key[1] for key in shared if len(key) == 2}
        payments = {key[1:] for key in shared if len(key) == 3}
        ledgers = {key[0] for key in shared if key[0]}
        comparable = and_(
            Record.review_status != ReviewStatus.REJECTED,
            or_(
                Record.document_type != DocumentType.LEDGER_ENTRY,
                Record.document_id.in_(ledgers),
            ),
        )
        payment = (Record.total, Record.invoice_date)
        if numbers:
            same = and_(comparable, Record.number_key.in_(numbers))
            self._add(session, same, Record.number_key, Record.supplier_name, Record.total)
        if payments:
            same = and_(comparable, tuple_(*payment).in_(payments))
            self._add(session, same, *payment, Record.supplier_name)
        for found in self._found.values():
            found.sort(key=lambda each: each[0])

    def _add(self, session: Session, same: ColumnElement[bool], *compared) -> None:
        ledger = case((Record.document_type == DocumentType.LEDGER_ENTRY, Record.document_id))
        first = (
            select(Record, Document.filename, Document.page_count)
            .join(Document, Document.id == Record.document_id)
            .where(same)
            .ext(distinct_on(ledger, *compared))
            .order_by(ledger, *compared, Record.document_id, Record.position)
            .options(load_only(*_COMPARED))
        )
        for record, filename, page_count in session.execute(first):
            known = KnownInvoice(
                record_id=str(record.id),
                label=_label(record, filename, page_count),
                invoice_number=record.invoice_number,
                supplier_name=record.supplier_name,
                invoice_date=record.invoice_date,
                total=record.total,
            )
            for key in _shared(record):
                self._found[key].append(((record.document_id, record.position), known))

    def than(self, record: Record) -> list[KnownInvoice]:
        """Those with the same number, then those with the same payment, each in order."""
        place_of = (record.document_id, record.position)
        earlier: list[KnownInvoice] = []
        for key in _shared(record):
            found = self._found[key]
            end = bisect_left(found, place_of, key=lambda each: each[0])
            earlier += [known for _, known in found[:end]]
        return earlier


_COMPARED = (
    Record.document_id,
    Record.position,
    Record.document_type,
    Record.invoice_number,
    Record.number_key,
    Record.supplier_name,
    Record.invoice_date,
    Record.total,
    Record.sheet,
    Record.row,
    Record.first_page,
)


def _shared(record: Record) -> Iterator[_Shared]:
    """What other records must have in common with this one to be looked at."""
    ledger = record.document_id if record.document_type == DocumentType.LEDGER_ENTRY else None
    if record.number_key:
        yield ledger, record.number_key
    if record.total is not None and record.invoice_date:
        yield ledger, record.total, record.invoice_date


def _label(record: Record, filename: str, page_count: int | None) -> str:
    only_page = page_count == 1 and not (record.sheet or record.row)
    return filename if only_page else f"{filename}, {place(record)}"


# --- The document as a whole --------------------------------------------------


def _check_as_a_whole(session: Session, document: Document, *, has_records: bool) -> None:
    session.execute(
        delete(ValidationIssue).where(
            ValidationIssue.document_id == document.id, ValidationIssue.record_id.is_(None)
        )
    )
    issues = [
        *_unreadable_pages(session, document),
        *_failed_extraction(session, document),
        *_read_later(session, document),
        *_illegible_pages(session, document),
        *_poor_scans(session, document),
    ]
    if not has_records and not any(issue.severity is Severity.ERROR for issue in issues):
        text = select(DocumentPage.number).where(
            DocumentPage.document_id == document.id, DocumentPage.text != ""
        )
        can_be_searched = session.scalar(text.limit(1)) is not None
        issues.append(
            Issue(
                code="no_invoice_found",
                severity=Severity.WARNING,
                message="No invoice was found in this document."
                f"{' Its text can still be searched.' if can_be_searched else ''}",
            )
        )
    session.add_all(_row(issue, document.id, None) for issue in issues)


def _unreadable_pages(session: Session, document: Document) -> list[Issue]:
    numbers = session.scalars(
        select(DocumentPage.number).where(
            DocumentPage.document_id == document.id, DocumentPage.error_code.is_not(None)
        )
    ).all()
    if not numbers:
        return []
    label = f"Page {numbers[0]}" if len(numbers) == 1 else f"Pages {in_words(numbers)}"
    verb = "is" if len(numbers) == 1 else "are"
    return [
        Issue(
            code="unreadable_pages",
            severity=Severity.ERROR,
            message=f"{label} could not be read and {verb} missing from the results.",
            actual=in_words(numbers),
        )
    ]


def _failed_extraction(session: Session, document: Document) -> Iterator[Issue]:
    """What is missing because the AI model could not be asked, or its answer not be used."""
    failed: defaultdict[JobKind, list[Job]] = defaultdict(list)
    query = select(Job).where(
        Job.document_id == document.id,
        Job.run == document.run,
        Job.kind.in_((JobKind.SPLIT, JobKind.EXTRACT)),
        Job.status == JobStatus.FAILED,
    )
    for job in session.scalars(query.order_by(Job.id)):
        failed[job.kind].append(job)

    def issue(what: str, jobs: Sequence[Job], numbers: Sequence[int] = ()) -> Issue:
        return Issue(
            code="extraction_failed",
            severity=Severity.ERROR,
            message=f"{what} {jobs[0].error_message or ''}".strip(),
            actual=in_words(numbers) or None,
        )

    split, extract = failed[JobKind.SPLIT], failed[JobKind.EXTRACT]
    if document.kind in WORKBOOKS:
        if split and (sheets := _unexplained_sheets(session, document)):
            names = [name for name in sheets if name]
            where = sheets_named(names) if names else "the file"
            yield issue(f"Nothing could be extracted from {where}.", split)
        if extract:
            missing = (document.invoices_expected or 0) - document.invoices_done
            what = count(missing, "invoice") if missing > 0 else "The fields"
            yield issue(f"{what} could not be extracted.", extract)
        return
    for jobs, numbers in (
        (split, _undivided_pages(session, document) if split else []),
        (extract, _unread_pages(session, document, extract)),
    ):
        if numbers:
            where = f"{'page' if len(numbers) == 1 else 'pages'} {in_words(numbers)}"
            yield issue(f"The fields on {where} could not be extracted.", jobs, numbers)


def _unexplained_sheets(session: Session, document: Document) -> Sequence[str | None]:
    query = select(DocumentPage.label).where(
        DocumentPage.document_id == document.id,
        DocumentPage.first_row == 1,
        DocumentPage.sheet_plan.is_(None),
    )
    return session.scalars(query.order_by(DocumentPage.number)).all()


def _undivided_pages(session: Session, document: Document) -> list[int]:
    """Pages that may belong to any invoice, and that none was found on."""
    spans = session.execute(
        select(Record.first_page, Record.last_page).where(Record.document_id == document.id)
    )
    known = {page for first, last in spans for page in range(first, last + 1)}
    known |= {page for group in groups(session, document.id) for page in group}
    with_text = session.scalars(
        select(DocumentPage.number)
        .where(DocumentPage.document_id == document.id, DocumentPage.text != "")
        .order_by(DocumentPage.number)
    )
    return [number for number in with_text if number not in known]


def _unread_pages(session: Session, document: Document, failed: Sequence[Job]) -> list[int]:
    found = set(session.scalars(select(Record.position).where(Record.document_id == document.id)))
    return [
        page
        for job in failed
        for group in job.payload["groups"]
        if group[0] not in found
        for page in group
    ]


def _read_later(session: Session, document: Document) -> list[Issue]:
    """Pages that could be read in the end, when their invoice was already in people's hands.

    What people did is never replaced, so they have to be told that there is more to see.
    """
    corrected = select(func.max(Correction.created_at)).where(Correction.record_id == Record.id)
    last_work = func.greatest(Record.created_at, Record.reviewed_at, corrected.scalar_subquery())
    theirs = session.execute(
        select(Record.first_page, Record.last_page, last_work).where(
            Record.document_id == document.id, worked_on()
        )
    ).all()
    if not theirs:
        return []
    worked_at = {page: at for first, last, at in theirs for page in range(first, last + 1)}
    read_at = dict(
        session.execute(
            select(DocumentPage.number, DocumentPage.read_at).where(
                DocumentPage.document_id == document.id
            )
        ).all()
    )
    numbers: list[int] = []
    for group in groups(session, document.id):
        times = [worked_at[page] for page in group if page in worked_at]
        numbers += [page for page in group if times and read_at[page] > min(times)]
    if not numbers:
        return []
    if len(numbers) == 1:
        message = (
            f"Page {numbers[0]} could be read this time, but its invoice was left as it is, "
            "because somebody had worked on it. Compare it with the page."
        )
    else:
        message = (
            f"Pages {in_words(numbers)} could be read this time, but their invoices were left as "
            "they are, because somebody had worked on them. Compare them with the pages."
        )
    return [
        Issue(
            code="read_later",
            severity=Severity.WARNING,
            message=message,
            actual=in_words(numbers),
        )
    ]


def _illegible_pages(session: Session, document: Document) -> list[Issue]:
    query = select(DocumentPage.number).where(
        DocumentPage.document_id == document.id, DocumentPage.warnings.contains(["illegible"])
    )
    numbers = session.scalars(query.order_by(DocumentPage.number)).all()
    if not numbers:
        return []
    if len(numbers) == 1:
        message = (
            f"Page {numbers[0]} has something on it, but no text could be made out. "
            "Look at the page. If there is an invoice on it, upload a better scan."
        )
    else:
        message = (
            f"Pages {in_words(numbers)} have something on them, but no text could be made out. "
            "Look at the pages. If there is an invoice on them, upload a better scan."
        )
    return [
        Issue(
            code="illegible_pages",
            severity=Severity.WARNING,
            message=message,
            actual=in_words(numbers),
        )
    ]


def _poor_scans(session: Session, document: Document) -> list[Issue]:
    query = select(DocumentPage.number, DocumentPage.ocr_confidence, DocumentPage.warnings).where(
        DocumentPage.document_id == document.id, DocumentPage.ocr_confidence.is_not(None)
    )
    numbers = [
        number
        for number, confidence, warnings in session.execute(query.order_by(DocumentPage.number))
        if is_hard_to_read(confidence, warnings) and "illegible" not in warnings
    ]
    if not numbers:
        return []
    one = len(numbers) == 1
    return [
        Issue(
            code="poor_scan",
            severity=Severity.INFO,
            message=f"{'Page' if one else 'Pages'} {in_words(numbers)} "
            f"{'was' if one else 'were'} hard to read. "
            f"Compare what was found with the {'page' if one else 'pages'}.",
            actual=in_words(numbers),
        )
    ]
