"""Getting the invoices out of a document, with the help of the AI model.

First it says where the invoices of a file start, or what the columns of a sheet hold. Then it
reads each invoice. The rows of a list need no further question, they are copied.

Most of the time goes by waiting for answers, so several questions are asked at once. What goes
wrong with one of them does not take the others with it.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import ExitStack
from functools import partial
from itertools import chain
from pathlib import Path
from types import TracebackType
from typing import Self
from uuid import UUID

import numpy as np
import structlog
from sqlalchemy import ColumnElement, and_, null, select, update
from sqlalchemy.exc import DataError, SQLAlchemyError
from sqlalchemy.orm import Session

from docintel.db.models import Document, DocumentPage, Job, Record
from docintel.domain.invoice import FieldStatus, Invoice, Lookalike
from docintel.extraction.answers import SheetAnswer
from docintel.extraction.at_once import Results, Task, at_once
from docintel.extraction.errors import AiError
from docintel.extraction.interpret import interpret
from docintel.extraction.invoices import PageImage, PartAnswer, read_invoice
from docintel.extraction.ledger import Entry, InvoiceList, lists_in
from docintel.extraction.sheets import read_plan
from docintel.extraction.splitting import find_starts
from docintel.pipeline.image import straighten
from docintel.pipeline.layout import Page
from docintel.pipeline.reader import open_source
from docintel.pipeline.spreadsheet import ROWS_PER_PAGE, Sheet, page_of
from docintel.processing.jobs import WRITE_EVERY, Lease, LeaseLost, Problem
from docintel.processing.planning import WORKBOOKS
from docintel.runtime import Runtime
from docintel.services import pages
from docintel.services.records import AFTER_ALL, new_record

log = structlog.get_logger(__name__)

ROWS_PER_WRITE = 500

type _Failed = dict[int, Exception]
"""What went wrong with a page, a sheet or an invoice, by the number that it goes by."""


def _concerns_all(error: Exception) -> bool:
    """Whether the next one would meet the same problem, or nobody waits for it any more."""
    if isinstance(error, AiError):
        # How long an answer takes depends on the question.
        return error.always or (error.temporary and error.code != "too_slow")
    return isinstance(error, (LeaseLost, SQLAlchemyError, MemoryError, OSError))


def _ask_all[T](runtime: Runtime, tasks: Iterable[Task[T]]) -> Iterator[Results[T]]:
    return at_once(tasks, runtime.assistant.at_once, ends=_concerns_all)


def _in_turn[T](tasks: Iterable[Task[T]]) -> Iterator[Results[T]]:
    """Do tasks one after the other that need no answer from anybody."""
    results: Results[T] = []
    since = time.monotonic()
    for number, task in tasks:
        try:
            results.append((number, task()))
        except Exception as error:
            if _concerns_all(error):
                raise
            results.append((number, error))
        if len(results) >= ROWS_PER_WRITE or time.monotonic() - since >= WRITE_EVERY:
            yield results
            results, since = [], time.monotonic()
    if results:
        yield results


def _failures(what: str, results: Results) -> _Failed:
    failed = {number: result for number, result in results if isinstance(result, Exception)}
    for number, error in failed.items():
        # What went wrong with the model has been logged where it was met.
        code, trace = (error.code, None) if isinstance(error, AiError) else (None, error)
        log.warning(f"{what}_failed", number=number, code=code, exc_info=trace)
    return failed


def _raise_one(failed: _Failed) -> None:
    """If another try can help with any of them, the job is worth it."""
    if failed:
        raise max(failed.values(), key=lambda error: Problem.of(error).temporary)


# --- Finding the invoices ----------------------------------------------------------


def split(runtime: Runtime, lease: Lease) -> None:
    """Ask on which pages an invoice starts, or what the sheets of a workbook hold."""
    with runtime.database.session() as session:
        document = lease.document(session)
    if document.kind in WORKBOOKS:
        _explain_sheets(runtime, lease, document)
    else:
        _divide_pages(runtime, lease)


def _divide_pages(runtime: Runtime, lease: Lease) -> None:
    with runtime.database.session() as session:
        unknown = set(
            session.scalars(
                select(DocumentPage.number).where(
                    DocumentPage.document_id == lease.document_id,
                    DocumentPage.starts_invoice.is_(None),
                )
            )
        )
    questions = (
        (numbers[0], partial(_ask_for_starts, runtime, lease.document_id, before, numbers))
        for before, numbers in lease.payload["questions"]
        if not unknown.isdisjoint(numbers)
    )

    def keep(session: Session, _: int, starts: dict[int, bool]) -> None:
        for value in (True, False):
            numbers = [number for number, is_start in starts.items() if is_start is value]
            session.execute(
                update(DocumentPage)
                .where(
                    DocumentPage.document_id == lease.document_id, DocumentPage.number.in_(numbers)
                )
                .values(starts_invoice=value)
            )

    _ask_each(runtime, lease, questions, keep)


def _ask_for_starts(
    runtime: Runtime, document_id: UUID, before: int | None, numbers: Sequence[int]
) -> dict[int, bool]:
    with runtime.database.session() as session:
        shown = pages.load(session, document_id, [before, *numbers] if before else numbers)
    previous = shown.pop(0) if before else None
    return find_starts(runtime.assistant, shown, previous)


def _explain_sheets(runtime: Runtime, lease: Lease, document: Document) -> None:
    sheets = _sheets(runtime, document)
    with runtime.database.session() as session:
        explained = _plans(session, document.id)
    questions = (
        (first_page, partial(read_plan, runtime.assistant, sheets[first_page]))
        for first_page in lease.payload["sheets"]
        if first_page not in explained
    )

    def keep(session: Session, first_page: int, plan: SheetAnswer) -> None:
        page = session.get_one(DocumentPage, (document.id, first_page))
        page.sheet_plan = plan.model_dump(mode="json")

    _ask_each(runtime, lease, questions, keep)


def _ask_each[T](
    runtime: Runtime,
    lease: Lease,
    questions: Iterable[Task[T]],
    keep: Callable[[Session, int, T], None],
) -> None:
    """Store every answer as soon as it is there."""
    failed: _Failed = {}
    for results in _ask_all(runtime, questions):
        failed |= _failures("question", results)
        answers = [
            (number, answer) for number, answer in results if not isinstance(answer, Exception)
        ]
        if answers:
            with runtime.database.session() as session, session.begin():
                lease.hold(session)
                for number, answer in answers:
                    keep(session, number, answer)
                lease.got_on(session)
    _raise_one(failed)


def _sheets(runtime: Runtime, document: Document) -> Mapping[int, Sheet]:
    with (
        runtime.storage.local(document.storage_key) as path,
        open_source(path, document.kind) as source,
    ):
        return source.sheets


def _plans(session: Session, document_id: UUID) -> dict[int, SheetAnswer]:
    """What is known about the sheets, each under the page that it starts on."""
    stored = session.execute(
        select(DocumentPage.number, DocumentPage.sheet_plan)
        .where(DocumentPage.document_id == document_id, DocumentPage.sheet_plan.is_not(None))
        .order_by(DocumentPage.number)
    )
    return {number: SheetAnswer.model_validate(plan) for number, plan in stored}


# --- Reading them ------------------------------------------------------------------


def extract(runtime: Runtime, lease: Lease) -> None:
    with runtime.database.session() as session:
        document = lease.document(session)
    if document.kind in WORKBOOKS:
        failed = _extract_workbook(runtime, lease, document)
    else:
        failed = _extract_pages(runtime, lease, document)
    _raise_one(failed)


def _extract_pages(runtime: Runtime, lease: Lease, document: Document) -> _Failed:
    with runtime.database.session() as session:
        settled = _settled(session, lease)
    left = {group[0]: group for group in lease.payload["groups"] if group[0] not in settled}
    failed: _Failed = {}
    try:
        for results in _read_each(runtime, lease, document, dict(left)):
            failed |= _keep_records(runtime, lease, results, left)
            for position, _ in results:
                group = left.pop(position)
                if position in failed:
                    left[position] = group  # behind the others, in case it is the only one
    finally:
        if left:
            _leave_only(runtime, lease, [*left.values()])
    return failed


def _settled(session: Session, lease: Lease) -> set[int]:
    """The positions that nobody has to look at again: their invoice is stored, or there is none.

    What was typed in is not among them.
    """
    stored = select(Record.position).where(
        Record.document_id == lease.document_id, Record.position < AFTER_ALL
    )
    return {*session.scalars(stored), *lease.payload.get("without", ())}


def _note_without(session: Session, lease: Lease, positions: Iterable[int]) -> None:
    """Nothing else says of what holds no invoice that it has been looked at."""
    job = session.get_one(Job, lease.job_id)
    job.payload = job.payload | {"without": [*job.payload.get("without", ()), *positions]}


def _leave_only(runtime: Runtime, lease: Lease, groups: list[list[int]]) -> None:
    """Reduce a job to what did not work. The next attempt takes it in this order."""
    with runtime.database.session() as session, session.begin():
        lease.hold(session)
        session.get_one(Job, lease.job_id).payload = {"groups": groups}


def _extract_workbook(runtime: Runtime, lease: Lease, document: Document) -> _Failed:
    sheets, model = _sheets(runtime, document), runtime.assistant.name
    lists: list[tuple[str | None, InvoiceList]] = []
    printed: dict[int, Sequence[int]] = {}
    with runtime.database.session() as session, session.begin():
        document = lease.hold(session)
        for first_page, plan in _plans(session, document.id).items():
            sheet = sheets[first_page]
            if plan.kind == "list":
                lists += [(sheet.name, one) for one in lists_in(sheet, first_page, plan)]
            elif plan.kind == "document":
                last_page = page_of(first_page, len(sheet.rows))
                printed[_row_of(first_page)] = range(first_page, last_page + 1)
        settled = _settled(session, lease)
        expected = sum(len(one.entries) for _, one in lists) + len(printed)
        document.invoices_expected = expected
        document.invoices_done = min(len(settled), expected)
    rows = (
        (position, partial(_copy_row, document.id, model, name, one, entry, position))
        for name, one in lists
        for entry in one.entries
        if (position := _row_of(one.page_of(entry.row), entry.row)) not in settled
    )
    printed = {position: group for position, group in printed.items() if position not in settled}
    failed: _Failed = {}
    for results in chain(_in_turn(rows), _read_each(runtime, lease, document, printed)):
        failed |= _keep_records(runtime, lease, results, printed)
    return failed


def _row_of(page: int, row: int = 1) -> int:
    """A row counted through all sheets, each of which starts on a page of its own."""
    return (page - 1) * ROWS_PER_PAGE + (row - 1) % ROWS_PER_PAGE + 1


def _copy_row(
    document_id: UUID, model: str, sheet: str | None, of: InvoiceList, entry: Entry, position: int
) -> Record:
    page = of.page_of(entry.row)
    invoice = of.read(entry)
    where = {"sheet": sheet, "row": entry.row}
    return new_record(document_id, position, (page, page), invoice, model, **where)


def _read_each(
    runtime: Runtime, lease: Lease, document: Document, groups: Mapping[int, Sequence[int]]
) -> Iterator[Results[Record | None]]:
    """Let the model read several invoices. Given are the pages of each, by its position."""
    with _Pictures(runtime, document) as pictures:
        questions = (
            (position, partial(_read_group, runtime, lease, document, pictures, group, position))
            for position, group in groups.items()
        )
        yield from _ask_all(runtime, questions)


def _read_group(
    runtime: Runtime,
    lease: Lease,
    document: Document,
    pictures: _Pictures,
    group: Sequence[int],
    position: int,
) -> Record | None:
    with runtime.database.session() as session:
        written_on = [page for page in pages.load(session, document.id, group) if page.text]
        known = _kept_parts(session, document.id, group)
    if not written_on:
        return None
    raw = read_invoice(
        runtime.assistant,
        written_on,
        pictures.of(written_on),
        known=known,
        keep=partial(_keep_part, runtime, lease),
    )
    invoice = interpret(raw, written_on)
    if not _is_invoice(invoice):
        return None
    span, sheet = (group[0], group[-1]), written_on[0].label
    return new_record(document.id, position, span, invoice, runtime.assistant.name, sheet=sheet)


def _kept_parts(session: Session, document_id: UUID, group: Sequence[int]) -> list[PartAnswer]:
    """What an earlier attempt has read of a long invoice, before it was stopped."""
    kept = select(DocumentPage.invoice_part).where(
        _belongs_to(document_id, group), DocumentPage.invoice_part.is_not(None)
    )
    return [PartAnswer.model_validate(part) for part in session.scalars(kept)]


def _keep_part(runtime: Runtime, lease: Lease, part: PartAnswer) -> None:
    with runtime.database.session() as session, session.begin():
        lease.hold(session)
        first_page = session.get_one(DocumentPage, (lease.document_id, part.pages[0]))
        first_page.invoice_part = part.model_dump(mode="json")
        lease.got_on(session)


def _forget_parts(session: Session, document_id: UUID, groups: Iterable[Sequence[int]]) -> None:
    for group in groups:
        if len(group) > 1:  # a single page is never read in parts
            session.execute(
                update(DocumentPage)
                .where(_belongs_to(document_id, group), DocumentPage.invoice_part.is_not(None))
                .values(invoice_part=null())
            )


def _belongs_to(document_id: UUID, group: Sequence[int]) -> ColumnElement[bool]:
    return and_(
        DocumentPage.document_id == document_id, DocumentPage.number.between(group[0], group[-1])
    )


def _is_invoice(invoice: Invoice) -> bool:
    """A letter or a contract must not turn into an empty invoice."""
    printed = (FieldStatus.FOUND, FieldStatus.UNCERTAIN, FieldStatus.INVALID)
    return (
        invoice.looks_like is not Lookalike.OTHER
        or invoice.invoice_number.status in printed
        or invoice.total.status in printed
        or any(item.amount is not None for item in invoice.line_items)
    )


class _Pictures:
    """Upright pictures of scanned pages, because the model reads more from them than OCR does.

    The file is fetched when the first one is wanted. It is opened anew for every picture: while
    a PDF is open, nobody else can use the library that reads them.
    """

    def __init__(self, runtime: Runtime, document: Document) -> None:
        self._runtime = runtime
        self._document = document
        self._fetched = ExitStack()
        self._fetching = threading.Lock()
        self._path: Path | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._fetched.__exit__(kind, error, trace)

    def of(self, shown: Sequence[Page]) -> PageImage:
        by_number = {page.number: page for page in shown}

        def draw(number: int) -> np.ndarray:
            with open_source(self._file(), self._document.kind) as source:
                picture = source.image(number)
            return straighten(picture, by_number[number].turn, by_number[number].skew)

        return draw

    def _file(self) -> Path:
        with self._fetching:
            if self._path is None:
                file = self._runtime.storage.local(self._document.storage_key)
                self._path = self._fetched.enter_context(file)
            return self._path


# --- Storing what was found ----------------------------------------------------------


def _keep_records(
    runtime: Runtime,
    lease: Lease,
    results: Results[Record | None],
    groups: Mapping[int, Sequence[int]],
) -> _Failed:
    """Given are the pages of each printed invoice, by its position. Returned is what failed."""
    failed = _failures("invoice", results)
    if len(failed) == len(results):
        return failed
    with runtime.database.session() as session, session.begin():
        document = lease.hold(session)
        failed |= _store(session, [found for _, found in results if isinstance(found, Record)])
        if without := [position for position, found in results if found is None]:
            _note_without(session, lease, without)
        read = [groups[at] for at, _ in results if at in groups and at not in failed]
        _forget_parts(session, document.id, read)
        if len(failed) < len(results):
            lease.got_on(session)
        done = document.invoices_done + len(results) - len(failed)
        document.invoices_done = min(done, document.invoices_expected or done)
    runtime.announce(document)
    return failed


def _store(session: Session, records: Sequence[Record]) -> _Failed:
    """All at once. If the database refuses something in one of them, one after the other."""
    try:
        with session.begin_nested():
            session.add_all(records)
    except DataError:
        log.warning("records_refused", exc_info=True)
    else:
        return {}
    refused: _Failed = {}
    for record in records:
        try:
            with session.begin_nested():
                session.add(record)
        except DataError as error:
            refused[record.position] = error
    return refused
