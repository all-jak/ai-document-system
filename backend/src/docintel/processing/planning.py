"""Deciding what has to be done next for a document.

Each stage is planned from what is stored already, not from what ran before. The same
code therefore starts a new document, continues after a stage, and repeats only the
missing part when a document is processed again.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from itertools import batched, pairwise
from typing import Any

from sqlalchemy import Select, delete, func, select, update
from sqlalchemy.orm import Session

from docintel.db.models import Chunk, Document, DocumentPage, Job, Record
from docintel.db.types import DocumentStatus, EventLevel, JobKind, JobStatus, ReviewStatus
from docintel.domain.invoice import DocumentType
from docintel.pipeline.errors import DocumentError
from docintel.pipeline.files import FileKind
from docintel.processing import jobs
from docintel.services import pages
from docintel.services.history import count, note
from docintel.services.records import worked_on
from docintel.settings import Settings

WORKBOOKS = (FileKind.SPREADSHEET, FileKind.CSV)
"""Files that are only useful as a whole, so they are never split into batches."""
PAGES_AT_ONCE = 20
"""Of so many pages, the AI model says in one answer where an invoice starts."""
QUESTIONS_PER_JOB = 10

type Payloads = list[dict[str, Any]]


def advance(
    session: Session, document: Document, settings: Settings, after: JobKind | None = None
) -> None:
    """Create the jobs of the next stage that has something to do."""
    session.flush()
    if after:
        _tell(session, document, after)
    stages = list(JobKind)
    for stage in stages[stages.index(after) + 1 if after else 0 :]:
        payloads = _PLANS[stage](session, document, settings)
        if payloads:
            document.stage = stage
            priority = _priority(document)
            session.add_all(
                Job(
                    document_id=document.id,
                    run=document.run,
                    kind=stage,
                    part=part,
                    payload=payload,
                    priority=priority,
                )
                for part, payload in enumerate(payloads, 1)
            )
            return
    document.stage = None


def fail(session: Session, document: Document, stage: str, code: str, message: str) -> None:
    """Give up on a document."""
    jobs.cancel(session, document.id)
    document.status = DocumentStatus.FAILED
    document.stage = None
    document.error_code, document.error_message = code, message
    document.finished_at = session.scalar(select(func.now()))
    note(session, document, stage, message, level=EventLevel.ERROR, code=code)


def _priority(document: Document) -> int:
    """0 goes first. A long document must not hold up the short ones behind it."""
    size = document.page_count or 0
    return 0 if size <= 10 else 3 if size <= 100 else 6 if size <= 1000 else 9


# --- What each stage has left to do -------------------------------------------


def _plan_inspect(session: Session, document: Document, settings: Settings) -> Payloads:
    return [{}] if document.page_count is None else []


def _plan_read(session: Session, document: Document, settings: Settings) -> Payloads:
    stored = set(
        session.scalars(select(DocumentPage.number).where(DocumentPage.document_id == document.id))
    )
    missing = [
        number for number in range(1, (document.page_count or 0) + 1) if number not in stored
    ]
    size = max(len(missing), 1) if document.kind in WORKBOOKS else settings.pages_per_job
    return [{"pages": list(batch)} for batch in batched(missing, size)]


def _plan_split(session: Session, document: Document, settings: Settings) -> Payloads:
    if document.pages_failed == document.page_count:
        raise DocumentError("unreadable", _nothing_readable(session, document))
    if document.kind in WORKBOOKS:
        sheets = session.scalars(_unexplained(document).order_by(DocumentPage.number)).all()
        if not sheets:
            return []
        document.invoices_expected = None  # there may be more than were known of
        return [{"sheets": list(sheets)}]
    with_text = session.execute(
        select(DocumentPage.number, DocumentPage.starts_invoice)
        .where(DocumentPage.document_id == document.id, DocumentPage.text != "")
        .order_by(DocumentPage.number)
    ).all()
    if len(with_text) == 1:
        _set_start(session, document, [with_text[0].number], True)
        return []
    new = {number for number, starts in with_text if starts is None}
    # What a page goes on with is another question once there is a new page before it.
    again = {number for (before, _), (number, _) in pairwise(with_text) if before in new} - new
    _set_start(session, document, again, None)
    questions = _questions([number for number, _ in with_text], new | again)
    return [{"questions": list(batch)} for batch in batched(questions, QUESTIONS_PER_JOB)]


def _unexplained(document: Document) -> Select[int]:
    """The first pages of the sheets of which nobody knows yet what they hold."""
    return select(DocumentPage.number).where(
        DocumentPage.document_id == document.id,
        DocumentPage.first_row == 1,
        DocumentPage.sheet_plan.is_(None),
    )


def _set_start(
    session: Session, document: Document, numbers: Collection[int], starts: bool | None
) -> None:
    session.execute(
        update(DocumentPage)
        .where(DocumentPage.document_id == document.id, DocumentPage.number.in_(numbers))
        .values(starts_invoice=starts)
    )


def _questions(
    with_text: Iterable[int], unknown: Collection[int]
) -> Iterator[tuple[int | None, list[int]]]:
    """Pages to ask about together, and the one before them, which is shown as well."""
    before: int | None = None
    asked: list[int] = []
    for number in with_text:
        if asked and (number not in unknown or len(asked) == PAGES_AT_ONCE):
            yield before, asked
            before, asked = asked[-1], []
        if number in unknown:
            asked.append(number)
        else:
            before = number
    if asked:
        yield before, asked


def _plan_extract(session: Session, document: Document, settings: Settings) -> Payloads:
    if document.kind in WORKBOOKS:
        expected = document.invoices_expected
        return [] if expected is not None and document.invoices_done >= expected else [{}]
    groups = pages.groups(session, document.id)
    theirs = session.execute(
        select(Record.first_page, Record.last_page).where(
            Record.document_id == document.id, worked_on()
        )
    ).all()
    kept = _still_valid(session, document, groups, _pages_of(theirs))
    covered = _pages_of([*theirs, *kept])
    missing = [group for group in groups if covered.isdisjoint(group)]
    document.invoices_done = len(theirs) + len(kept)
    document.invoices_expected = document.invoices_done + len(missing)
    return [{"groups": list(batch)} for batch in batched(missing, settings.invoices_per_job)]


type _Span = Sequence[int]
"""The first and the last page of an invoice."""


def _pages_of(spans: Iterable[_Span]) -> set[int]:
    return {page for first, last in spans for page in range(first, last + 1)}


def _still_valid(
    session: Session, document: Document, groups: list[list[int]], taken: set[int]
) -> list[_Span]:
    """Extracted records whose pages are the same as before. The others are deleted.

    ``taken`` are the pages of invoices that somebody worked on. Those are never deleted, and
    whatever shares its pages with them stays as people have seen it.
    """
    read_at = dict(
        session.execute(
            select(DocumentPage.number, DocumentPage.read_at).where(
                DocumentPage.document_id == document.id
            )
        ).all()
    )
    group_of = {page: group for group in groups for page in group}
    kept: list[_Span] = []
    extracted = select(Record).where(Record.document_id == document.id, ~worked_on())
    for record in session.scalars(extracted):
        span = (record.first_page, record.last_page)
        # If nobody could say this time where its invoice starts, there is nothing better.
        group = group_of.get(record.first_page)
        read_later = any(read_at[page] > record.created_at for page in group or ())
        same_pages = group is None or (group[0], group[-1]) == span
        if (same_pages and not read_later) or not taken.isdisjoint(group or ()):
            kept.append(span)
        else:
            session.delete(record)
    session.flush()
    return kept


def _plan_finish(session: Session, document: Document, settings: Settings) -> Payloads:
    return [{}]


def _plan_index(session: Session, document: Document, settings: Settings) -> Payloads:
    session.execute(delete(Chunk).where(Chunk.document_id == document.id))
    document.indexed_at = None
    # The rows of a ledger are found as records. Its pages would only repeat them.
    ledger_pages = select(Record.first_page).where(
        Record.document_id == document.id, Record.document_type == DocumentType.LEDGER_ENTRY
    )
    numbers = session.scalars(
        select(DocumentPage.number)
        .where(
            DocumentPage.document_id == document.id,
            DocumentPage.text != "",
            DocumentPage.number.not_in(ledger_pages),
        )
        .order_by(DocumentPage.number)
    ).all()
    payloads: Payloads = [
        {"pages": list(batch)} for batch in batched(numbers, settings.pages_per_job)
    ]
    has_records = session.scalar(
        select(Record.id).where(Record.document_id == document.id).limit(1)
    )
    if has_records:
        payloads.append({"records": True})
    if not payloads:
        # An empty page has nothing to find, so no job will be there to say that it is over.
        document.indexed_at = session.scalar(select(func.clock_timestamp()))
    return payloads


_PLANS: dict[JobKind, Callable[[Session, Document, Settings], Payloads]] = {
    JobKind.INSPECT: _plan_inspect,
    JobKind.READ: _plan_read,
    JobKind.SPLIT: _plan_split,
    JobKind.EXTRACT: _plan_extract,
    JobKind.FINISH: _plan_finish,
    JobKind.INDEX: _plan_index,
}


def _nothing_readable(session: Session, document: Document) -> str:
    first = session.scalar(
        select(DocumentPage.error_message)
        .where(DocumentPage.document_id == document.id)
        .order_by(DocumentPage.number)
        .limit(1)
    )
    if document.page_count == 1:
        return first or "The page could not be read."
    return f"None of the {document.page_count} pages could be read. {first or ''}".strip()


# --- What people are told when a stage is over ----------------------------------


def _tell(session: Session, document: Document, stage: JobKind) -> None:
    match stage:
        case JobKind.INSPECT if document.kind in WORKBOOKS:
            message = "Opened"
        case JobKind.INSPECT:
            message = f"Opened, {count(document.page_count or 0, 'page')}"
        case JobKind.READ if document.kind in WORKBOOKS:
            message = _sheets_read(session, document)
        case JobKind.READ:
            message = f"Read {count(document.pages_done - document.pages_failed, 'page')}"
            if document.pages_failed:
                message += f", {document.pages_failed:,} could not be read"
        case JobKind.SPLIT if document.kind in WORKBOOKS:
            for message in _left_out(session, document):
                note(session, document, stage, message)
            return
        case JobKind.SPLIT:
            groups = pages.groups(session, document.id)
            if not groups:
                return
            message = f"Divided into {count(len(groups), 'document')}"
        case JobKind.EXTRACT:
            message = _found(session, document)
        case JobKind.FINISH:
            message = _checked(session, document)
        case JobKind.INDEX if document.indexed_at is None:
            return  # what went wrong has been said already
        case JobKind.INDEX:
            message = "Added to search"
    note(session, document, stage, message)


def _sheets_read(session: Session, document: Document) -> str:
    rows = DocumentPage.last_row - DocumentPage.first_row + 1
    sheets, total = session.execute(
        select(func.count(DocumentPage.label.distinct()), func.sum(rows)).where(
            DocumentPage.document_id == document.id
        )
    ).one()
    read = f"{count(sheets, 'sheet')} with " if sheets else ""
    return f"Read {read}{count(total or 0, 'row')}"


def _left_out(session: Session, document: Document) -> Iterator[str]:
    """What in a workbook holds no invoice, so that nobody has to look for it."""
    sheets = session.execute(
        select(DocumentPage.label, DocumentPage.sheet_plan)
        .where(DocumentPage.document_id == document.id, DocumentPage.first_row == 1)
        .order_by(DocumentPage.number)
    )
    plans = [(sheet, plan) for sheet, plan in sheets if plan]
    for sheet, plan in plans:
        if rows := plan["other_rows"]:
            what, hold = ("row", "holds") if len(rows) == 1 else ("rows", "hold")
            place = f" of sheet {sheet}" if sheet else ""
            yield f"Left out {what} {pages.in_words(rows)}{place}, which {hold} no invoice"
    without = [sheet for sheet, plan in plans if plan["kind"] == "other" and sheet]
    if without:
        yield f"No invoices on {pages.sheets_named(without)}"


def _found(session: Session, document: Document) -> str:
    query = select(Record.first_page, Record.last_page).where(Record.document_id == document.id)
    spans = session.execute(query).all()
    message = f"Found {count(len(spans), 'invoice')}"
    if not spans or document.kind in WORKBOOKS:
        return message
    failed = session.scalars(
        select(Job.payload).where(
            Job.document_id == document.id,
            Job.run == document.run,
            Job.kind == JobKind.EXTRACT,
            Job.status == JobStatus.FAILED,
        )
    )
    unread = {page for payload in failed for group in payload["groups"] for page in group}
    known = unread | _pages_of(spans)
    without = [
        page for group in pages.groups(session, document.id) for page in group if page not in known
    ]
    if without:
        where = "page" if len(without) == 1 else "pages"
        message += f", none on {where} {pages.in_words(without)}"
    return message


def _checked(session: Session, document: Document) -> str:
    waiting = session.scalar(
        select(func.count())
        .select_from(Record)
        .where(
            Record.document_id == document.id,
            Record.review_status == ReviewStatus.NEEDS_REVIEW,
        )
    )
    if waiting:
        return f"Checked, {count(waiting, 'invoice needs', 'invoices need')} a look"
    if document.status is DocumentStatus.NEEDS_REVIEW:
        return "Checked, the document needs a look"
    return "Checked, nothing to correct"
