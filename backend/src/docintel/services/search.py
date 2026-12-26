"""Finding invoices and pages: by number, amount or name, by words, and by meaning.

An invoice number, an amount or the name of a supplier that matches exactly comes first.
Then come the texts that have every word that was typed.

Beginnings of words and similar meanings are weaker signs. Each way of searching gives a
ranked list, and the lists are merged by rank, because their scores can't be compared.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from uuid import UUID

import numpy as np
from sqlalchemy import (
    ColumnElement,
    and_,
    func,
    literal,
    or_,
    select,
    text,
    true,
    tuple_,
)
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

from docintel.db.models import Chunk, Document, DocumentPage, Meaning, Record
from docintel.db.types import ChunkKind, ReviewStatus
from docintel.domain.amounts import parse_amount
from docintel.domain.identity import company_key
from docintel.domain.invoice import DocumentType
from docintel.pipeline.files import FileKind
from docintel.runtime import Runtime
from docintel.services.meanings import IfPossible
from docintel.services.texts import Token, tidy, tokens

CANDIDATES = 300
"""How many matches each way of searching looks at. More than anyone pages through."""
NEAREST = 100
SIMILAR = 0.35
"""How close a meaning has to be (cosine similarity). With the default model, all of 55
questions about goods in other words or languages reach this, and 7 of 30 questions about
something else."""
NEARLY = 0.1
"""How much further off than the best match others may be. Without this limit, one in three
of the invoices listed for such a question is about it, and with it two in three."""
SMOOTHING = 60
"""The usual constant of reciprocal rank fusion."""

LONGEST_QUERY = 300
MOST_WORDS = 12
LONGEST_NUMBER = 5
"""An invoice number may be typed as up to this many words."""
SNIPPET = 180

_QUOTED = re.compile(r'"([^"]*)"')
_COMMON = frozenset(
    [
        "all",
        "and",
        "any",
        "are",
        "das",
        "den",
        "der",
        "des",
        "die",
        "ein",
        "eine",
        "for",
        "from",
        "für",
        "has",
        "las",
        "les",
        "los",
        "mit",
        "que",
        "the",
        "und",
        "una",
        "une",
        "von",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "with",
        "an",
        "as",
        "at",
        "be",
        "by",
        "de",
        "di",
        "du",
        "el",
        "en",
        "et",
        "im",
        "in",
        "is",
        "it",
        "la",
        "le",
        "me",
        "my",
        "of",
        "on",
        "or",
        "to",
        "un",
        "we",
        "zu",
        "invoice",
        "invoices",
        "receipt",
        "receipts",
        "credit",
        "note",
        "ledger",
        "entry",
        "total",
    ]
)
"""Words that say nothing about which document is meant."""


@dataclass(frozen=True, slots=True)
class Filters:
    """Every filter is about invoices, so setting one leaves out pages without any."""

    currency: str | None = None
    supplier: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    total_min: Decimal | None = None
    total_max: Decimal | None = None
    status: ReviewStatus | None = None
    document_type: DocumentType | None = None

    def conditions(self) -> list[ColumnElement[bool]]:
        rules: list[ColumnElement[bool]] = []
        if self.currency:
            rules.append(Record.currency == self.currency)
        if self.supplier:
            name = company_key(self.supplier) or self.supplier
            rules.append(Record.supplier_key.contains(name, autoescape=True))
        if self.date_from:
            rules.append(Record.invoice_date >= self.date_from)
        if self.date_to:
            rules.append(Record.invoice_date <= self.date_to)
        if self.total_min is not None:
            rules.append(Record.total >= self.total_min)
        if self.total_max is not None:
            rules.append(Record.total <= self.total_max)
        if self.status:
            rules.append(Record.review_status == self.status)
        if self.document_type:
            rules.append(Record.document_type == self.document_type)
        return rules


@dataclass(frozen=True, slots=True)
class Piece:
    text: str
    match: bool = False


@dataclass(frozen=True, slots=True)
class Hit:
    """An invoice, or a page of a document that has none there."""

    document_id: UUID
    filename: str
    kind: FileKind
    page: int
    sheet: str | None = None
    row: int | None = None
    snippet: list[Piece] = field(default_factory=list)
    record_id: UUID | None = None
    document_type: DocumentType | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    total: Decimal | None = None
    currency: str | None = None
    status: ReviewStatus | None = None


@dataclass(frozen=True, slots=True)
class Results:
    hits: list[Hit]
    more: bool


def search(
    runtime: Runtime, query: str, filters: Filters, limit: int = 25, offset: int = 0
) -> Results:
    """Without a query, list the invoices that pass the filters, newest upload first."""
    question = Question.of(query)
    asked = [question.text] if question.has_meaning else []
    vector = next(iter(IfPossible(runtime.embedder).embed(asked)), None)
    with runtime.database.session() as session, session.begin():
        # The best way to run a query depends on what was typed. From the sixth time on,
        # PostgreSQL would go on with the same one for everything, which can take five times
        # as long.
        session.execute(text("SET LOCAL plan_cache_mode = force_custom_plan"))
        if not query.strip():
            return _newest(session, filters, limit, offset)
        if not question.typed and not question.phrases:
            return Results([], more=False)
        named = _from_supplier(session, question, filters)
        exact = _exactly(session, question, filters)
        whole, partly = _by_words(session, question, filters)
        similar = [] if vector is None else _by_meaning(session, vector, filters)
        places = _merge(named, exact, whole, [partly, similar])
        shown = places[offset : offset + limit]
        return Results(_load(session, shown, question), more=len(places) > offset + limit)


# --- What was asked ----------------------------------------------------------


def _parts(text: str) -> list[str]:
    return [token.word for token in tokens(text)]


def _together(parts: Sequence[str], ending: str = "") -> str:
    """Words that have to stand side by side."""
    return f"({' <-> '.join(f"'{part}'" for part in parts)}{ending})"


@dataclass(frozen=True, slots=True)
class Question:
    text: str
    typed: list[list[str]]
    """Everything between two spaces, in its parts: ``OAK-77`` has two. A single part of a
    number is on many invoices, so they only count together."""
    phrases: list[list[str]]
    """What was put in quotes."""

    @classmethod
    def of(cls, query: str) -> Question:
        cleaned = tidy(query)[:LONGEST_QUERY]
        phrases = map(_parts, _QUOTED.findall(cleaned))
        typed = map(_parts, _QUOTED.sub(" ", cleaned).split())
        return cls(cleaned, [*filter(None, typed)][:MOST_WORDS], [*filter(None, phrases)])

    @property
    def words(self) -> list[str]:
        return [part for word in self.typed for part in word]

    @property
    def has_meaning(self) -> bool:
        """Numbers have none, and quotes ask for the words themselves."""
        return not self.phrases and any(all(map(str.isalpha, word)) for word in self.typed)

    @property
    def _telling(self) -> list[list[str]]:
        telling = [word for word in self.typed if not _COMMON.issuperset(word)]
        return self.phrases + telling or self.typed

    @property
    def whole_words(self) -> str:
        """All words that say something, as they are."""
        return " & ".join(map(_together, self._telling))

    @property
    def all_words(self) -> str:
        """All words, each of which may be only the beginning of one."""
        return " & ".join(
            [_together(phrase) for phrase in self.phrases]
            + [_together(word, ":*") for word in self.typed]
        )

    @property
    def any_word(self) -> str:
        long = [word for word in self.typed if sum(map(len, word)) > 2]
        return " | ".join(_together(word) for word in long if not _COMMON.issuperset(word))

    @property
    def telling_words(self) -> list[str]:
        """The words to point at in what was found."""
        return [part for word in self._telling for part in word]

    @property
    def number_keys(self) -> set[str]:
        """Neighbouring words that may be one invoice number: ``oak 77`` is ``OAK-77``."""
        words = self.words
        count = len(words)
        runs = [
            (start, end)
            for start in range(count)
            for end in range(start + 1, min(count, start + LONGEST_NUMBER) + 1)
        ]
        keys = {run: "".join(words[slice(*run)]).upper() for run in runs}
        return {
            key
            for run, key in keys.items()
            if any(letter.isdigit() for letter in key) and (len(key) > 3 or run == (0, count))
        }

    @property
    def amount(self) -> Decimal | None:
        return parse_amount(self.text)

    @property
    def suppliers(self) -> set[str]:
        """The name that was typed, if it is one: all of the question, or all but the words
        around it that say nothing, as in ``invoices from Oakline Ltd``."""
        if self.phrases:
            return set()
        words = self.text.split()
        telling = [index for index, word in enumerate(words) if word.casefold() not in _COMMON]
        inner = words[telling[0] : telling[-1] + 1] if telling else []
        return {key for name in (self.text, " ".join(inner)) if (key := company_key(name))}


# --- Ways of searching -------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Place:
    """Where something was found."""

    document_id: UUID
    page: int
    record_id: UUID | None
    chunk_id: UUID | None

    @property
    def key(self) -> UUID:
        return self.record_id or self.document_id


_PLACE = (Chunk.document_id, Chunk.page, Chunk.record_id, Chunk.id)


def _from_supplier(session: Session, question: Question, filters: Filters) -> list[Place]:
    names = question.suppliers
    return _invoices(session, Record.supplier_key.in_(names), filters) if names else []


def _exactly(session: Session, question: Question, filters: Filters) -> list[Place]:
    matches: list[ColumnElement[bool]] = []
    if keys := question.number_keys:
        matches.append(Record.number_key.in_(keys))
    if (amount := question.amount) is not None:
        matches.append(Record.total.in_((amount, -amount)))
    return _invoices(session, or_(*matches), filters) if matches else []


def _invoices(session: Session, match: ColumnElement[bool], filters: Filters) -> list[Place]:
    """The newest first, and those of one file as they stand in it."""
    found = session.execute(
        select(Record.document_id, Record.first_page, Record.id, Chunk.id)
        .outerjoin(Chunk, and_(Chunk.record_id == Record.id, Chunk.kind == ChunkKind.RECORD))
        .where(match, *filters.conditions())
        .order_by(Record.document_id.desc(), Record.position)
        .limit(CANDIDATES)
    )
    return [Place(*row) for row in found]


def _by_words(
    session: Session, question: Question, filters: Filters
) -> tuple[list[Place], list[Place]]:
    """Where every word is that says something, and where some are, or their beginnings."""
    whole = _matching(session, question.whole_words, filters)
    if len(whole) == CANDIDATES:
        return whole, []
    partly = _matching(session, question.all_words, filters)
    if not whole and not partly and not question.phrases and question.any_word:
        partly = _matching(session, question.any_word, filters)
    return whole, partly


def _matching(session: Session, words: str, filters: Filters) -> list[Place]:
    query = literal(words, TSQUERY)
    rank = func.ts_rank(Chunk.words, query, 1)  # long pieces of text have no advantage
    found = session.execute(
        select(*_PLACE)
        .where(Chunk.words.op("@@")(query), *_within(filters))
        .order_by(rank.desc(), Chunk.id.desc())
        .limit(CANDIDATES)
    )
    return [Place(*row) for row in found]


def _by_meaning(session: Session, vector: np.ndarray, filters: Filters) -> list[Place]:
    # With filters, the index has to go on until it found enough that passes them.
    session.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
    session.execute(text(f"SET LOCAL hnsw.ef_search = {NEAREST}"))
    distance = Meaning.embedding.cosine_distance(vector)
    meant = select(Chunk.id).where(Chunk.meaning_id == Meaning.id, *_within(filters))
    near = (
        select(Meaning.id, Meaning.kind, distance.label("rank"))
        .where(meant.exists())
        .order_by(distance)
        .limit(NEAREST)
        .subquery()
    )
    # A whole page is never as close to a question as the name of an article is.
    best = func.min(near.c.rank).over(partition_by=near.c.kind)
    judged = select(near, (near.c.rank - best).label("behind")).subquery()
    newest = (
        select(*_PLACE)
        .where(Chunk.meaning_id == judged.c.id, *_within(filters))
        .order_by(Chunk.id.desc())
        .limit(CANDIDATES)
        .lateral()
    )
    found = session.execute(
        select(newest)
        .select_from(judged.join(newest, true()))
        .where(judged.c.rank <= 1 - SIMILAR, judged.c.behind <= NEARLY)
        .order_by(judged.c.rank, newest.c.id.desc())
        .limit(CANDIDATES)
    )
    return [Place(*row) for row in found]


def _within(filters: Filters) -> list[ColumnElement[bool]]:
    """Restrict pieces of text to invoices that pass the filters."""
    conditions = filters.conditions()
    return [Chunk.record_id.in_(select(Record.id).where(*conditions))] if conditions else []


def _merge(
    named: Sequence[Place],
    exact: Sequence[Place],
    whole: Sequence[Place],
    others: Iterable[Sequence[Place]],
) -> list[Place]:
    """One place per invoice, or per document outside of invoices, best first."""
    places: dict[UUID, Place] = {}
    scores: dict[UUID, float] = {}
    for found in (whole, *others):
        ranked = dict.fromkeys(place.key for place in found)
        for place in found:
            places.setdefault(place.key, place)
        for rank, key in enumerate(ranked, 1):
            scores[key] = scores.get(key, 0) + 1 / (SMOOTHING + rank)
    for place in (*named, *exact):
        places.setdefault(place.key, place)
    # The name of a supplier doesn't say which of its invoices is meant. They stay in order.
    scores |= {place.key: -rank for rank, place in enumerate(named)}
    sure = [{place.key for place in found} for found in (named, exact, whole)]

    def worth(key: UUID) -> tuple[list[bool], float, UUID]:
        return [key in found for found in sure], scores.get(key, 0), key

    return [places[key] for key in sorted(places, key=worth, reverse=True)]


# --- What is shown -----------------------------------------------------------


def _newest(session: Session, filters: Filters, limit: int, offset: int) -> Results:
    found = session.execute(
        select(Record, Document)
        .join(Record.document)
        .where(*filters.conditions())
        .order_by(Record.document_id.desc(), Record.position)
        .limit(limit + 1)
        .offset(offset)
    ).all()
    hits = [_hit(record, document, record.first_page, []) for record, document in found[:limit]]
    return Results(hits, more=len(found) > limit)


def _load(session: Session, places: Sequence[Place], question: Question) -> list[Hit]:
    chunks = select(Chunk.id, Chunk.record_id, Chunk.kind, Chunk.text).where(
        or_(
            Chunk.id.in_({place.chunk_id for place in places}),
            and_(
                Chunk.record_id.in_({place.record_id for place in places}),
                Chunk.kind == ChunkKind.RECORD,
            ),
        )
    )
    files = select(Document).where(Document.id.in_({place.document_id for place in places}))
    sheets = select(DocumentPage.document_id, DocumentPage.number, DocumentPage.label).where(
        tuple_(DocumentPage.document_id, DocumentPage.number).in_(
            [(place.document_id, place.page) for place in places if not place.record_id]
        )
    )
    found = select(Record).where(Record.id.in_({place.record_id for place in places}))
    stored: dict[UUID | None, str] = {}
    sentences: dict[UUID | None, str] = {}
    topics: dict[UUID | None, str] = {}
    for chunk_id, record_id, kind, content in session.execute(chunks):
        stored[chunk_id] = content
        if kind is ChunkKind.RECORD:
            sentences[record_id] = content
        elif kind is ChunkKind.TOPIC:
            topics[chunk_id] = content
    documents = {document.id: document for document in session.scalars(files)}
    labels = {(row.document_id, row.number): row.label for row in session.execute(sheets)}
    records = {record.id: record for record in session.scalars(found)}
    words = question.telling_words
    hits: list[Hit] = []
    for place in places:
        found_in = stored.get(place.chunk_id, "")
        quote = _quote(found_in, sentences.get(place.record_id, ""), words)
        snippet = _snippet(quote, words, topics.get(place.chunk_id, ""))
        document = documents[place.document_id]
        if place.record_id:
            hits.append(_hit(records[place.record_id], document, place.page, snippet))
        else:
            hits.append(
                Hit(
                    document_id=document.id,
                    filename=document.filename,
                    kind=document.kind,
                    page=place.page,
                    sheet=labels.get((document.id, place.page)),
                    snippet=snippet,
                )
            )
    return hits


def _hit(record: Record, document: Document, page: int, snippet: list[Piece]) -> Hit:
    return Hit(
        document_id=document.id,
        filename=document.filename,
        kind=document.kind,
        page=page,
        sheet=record.sheet,
        row=record.row,
        snippet=snippet,
        record_id=record.id,
        document_type=record.document_type,
        invoice_number=record.invoice_number,
        invoice_date=record.invoice_date,
        supplier_name=record.supplier_name,
        customer_name=record.customer_name,
        total=record.total,
        currency=record.currency,
        status=record.review_status,
    )


def _quote(found_in: str, sentence: str, words: Sequence[str]) -> str:
    """What to take a snippet from.

    The number, the names and the total of an invoice are shown with it anyway. So what was
    bought says more, unless the words were found somewhere else.
    """
    _, _, goods = sentence.partition("\n")
    if goods and (_matches(tokens(goods), words) or not _matches(tokens(found_in), words)):
        return goods
    return found_in


def _matches(found: Sequence[Token], words: Sequence[str]) -> list[Token]:
    return [token for token in found if token.word.startswith(tuple(words))]


def _snippet(stored: str, words: Sequence[str], topic: str) -> list[Piece]:
    """The stretch of a text with the most matches, in matching and other pieces.

    What was found by its meaning doesn't have the words. Then the topic is what matches.
    """
    found = tokens(stored)
    matches = _matches(found, words) or _all_of(stored, topic)
    first = max(
        matches,
        key=lambda one: sum(one.start <= other.start < one.start + SNIPPET for other in matches),
        default=None,
    )
    start = _start(stored, found, first)
    end = max(
        (token.end for token in found if token.start >= start and token.end <= start + SNIPPET),
        default=min(len(stored), start + SNIPPET),
    )
    end = len(stored) if len(stored) - end < 3 else end
    pieces: list[Piece] = [Piece("… ")] if start else []
    at = start
    for token in matches:
        if start <= token.start and token.end <= end:
            pieces += [
                Piece(_line(stored[at : token.start])),
                Piece(stored[token.start : token.end], True),
            ]
            at = token.end
    pieces.append(Piece(_line(stored[at:end])))
    pieces += [Piece(" …")] if end < len(stored) else []
    return [piece for piece in pieces if piece.text]


def _all_of(stored: str, topic: str) -> list[Token]:
    start = stored.find(topic) if topic else -1
    return [] if start < 0 else [Token(topic, start, start + len(topic))]


def _start(stored: str, found: Sequence[Token], first: Token | None) -> int:
    """Begin a little before the first match, at the beginning of a word."""
    if first is None or first.start <= SNIPPET // 3:
        return 0
    earliest = first.start - SNIPPET // 4
    return next(token.start for token in found if token.start >= earliest)


def _line(text: str) -> str:
    return text.replace("\n", " ")
