"""What search knows about pages and records."""

from __future__ import annotations

import hashlib
from collections.abc import Collection, Iterable, Sequence
from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from docintel.db.models import Chunk, Meaning, Record
from docintel.db.types import ChunkKind
from docintel.domain.invoice import DocumentType
from docintel.runtime import Embedder
from docintel.services.texts import LONGEST, describe, for_index, goods

UNUSED_FOR = timedelta(days=1)
"""Long enough that no job is about to use it."""


def page_chunks(
    session: Session,
    embedder: Embedder,
    document_id: UUID,
    pieces: Sequence[tuple[int, str]],
    invoice_pages: Collection[int],
) -> list[Chunk]:
    """Pieces of pages, given with their page numbers.

    The meaning of an invoice lies in what was bought, which its record knows better than the
    page does with all the names and numbers around it. So those pages are found by their
    words only, which also saves nearly all of the time that indexing takes.
    """
    free = [text for page, text in pieces if page not in invoice_pages]
    meanings = _meanings(session, embedder, ChunkKind.PAGE, free)
    return [
        Chunk(
            document_id=document_id,
            kind=ChunkKind.PAGE,
            page=page,
            text=text,
            words=for_index(text),
            meaning_id=None if page in invoice_pages else meanings.get(text),
        )
        for page, text in pieces
    ]


def invoices_on(session: Session, document_id: UUID, first: int, last: int) -> dict[int, UUID]:
    """Which invoice each of these pages belongs to.

    One that was added by hand may lie within a longer one. Its pages are its own. A page on
    which two begin belongs to the first of them.
    """
    spans = session.execute(
        select(Record.first_page, Record.last_page, Record.id)
        .where(
            Record.document_id == document_id,
            Record.first_page <= last,
            Record.last_page >= first,
        )
        .order_by(Record.first_page, Record.position.desc())
    )
    return {page: id for start, end, id in spans for page in range(start, end + 1)}


def claim_pages(session: Session, record: Record) -> None:
    """Let the search know which pages belong to an invoice that was added by hand."""
    owners = invoices_on(session, record.document_id, record.first_page, record.last_page)
    own = [page for page, owner in owners.items() if owner == record.id]
    pieces = update(Chunk).where(
        Chunk.document_id == record.document_id,
        Chunk.kind == ChunkKind.PAGE,
        Chunk.page.in_(own),
    )
    session.execute(pieces.values(record_id=record.id))


def forget_records(session: Session, record_ids: Collection[UUID]) -> None:
    """Make room for new chunks of these records. The pages they are on stay as they are."""
    session.execute(
        delete(Chunk).where(Chunk.record_id.in_(record_ids), Chunk.kind != ChunkKind.PAGE)
    )


def record_chunks(session: Session, embedder: Embedder, records: Sequence[Record]) -> list[Chunk]:
    """One searchable sentence per record, and the meaning of each thing that was bought.

    One vector for all of it would be the average of gloves, licences and coffee, which is
    close to nothing.

    Rows of a ledger are found by their words only. There can be a hundred thousand of
    them, and a vector says little about a number, a name and an amount.
    """
    topics = {
        record.id: [text[:LONGEST] for text in goods(record) or [record.supplier_name] if text]
        for record in records
        if record.document_type != DocumentType.LEDGER_ENTRY
    }
    every = [text for texts in topics.values() for text in texts]
    meanings = _meanings(session, embedder, ChunkKind.TOPIC, every)
    chunks: list[Chunk] = []
    for record in records:
        sentence = describe(record)
        whole = Chunk(
            document_id=record.document_id,
            record_id=record.id,
            kind=ChunkKind.RECORD,
            page=record.first_page,
            text=sentence,
            words=for_index(sentence, record.number_key or ""),
        )
        chunks.append(whole)
        chunks += [
            Chunk(
                document_id=record.document_id,
                record_id=record.id,
                kind=ChunkKind.TOPIC,
                page=record.first_page,
                text=text,
                words="",
                meaning_id=meanings[text],
            )
            for text in topics.get(record.id, ())
            if text in meanings
        ]
    return chunks


def forget_unused(session: Session) -> int:
    """Remove the vectors of texts that are gone, and say how many there were."""
    used = select(Chunk.id).where(Chunk.meaning_id == Meaning.id).exists()
    old = Meaning.created_at < func.now() - UNUSED_FOR
    removed = session.scalars(delete(Meaning).where(old, ~used).returning(Meaning.id))
    return len(removed.all())


def _meanings(
    session: Session, embedder: Embedder, kind: ChunkKind, texts: Iterable[str]
) -> dict[str, UUID]:
    """Where the vector of each text is kept. The model only looks at texts that are new.

    The same goods are on many invoices, so this is most of the work that search needs. An
    embedder without vectors to offer leaves the new texts out.
    """
    digests = {text: _digest(embedder, text) for text in texts}
    known = _stored(session, kind, digests.values())
    new = sorted(text for text, digest in digests.items() if digest not in known)
    if new and (vectors := embedder.embed(new)):
        rows = [
            {"kind": kind, "digest": digests[text], "embedding": vector}
            for text, vector in zip(new, vectors, strict=True)
        ]
        # Another worker may have met the same text. Because both go through their texts in
        # the same order, they can't end up waiting for each other.
        session.execute(insert(Meaning).on_conflict_do_nothing(), rows)
        known |= _stored(session, kind, [digests[text] for text in new])
    return {text: known[digest] for text, digest in digests.items() if digest in known}


def _stored(session: Session, kind: ChunkKind, digests: Collection[str]) -> dict[str, UUID]:
    found = select(Meaning.digest, Meaning.id).where(
        Meaning.kind == kind, Meaning.digest.in_(digests)
    )
    return dict(session.execute(found).all())


def _digest(embedder: Embedder, text: str) -> str:
    return hashlib.sha256(f"{embedder.name}\n{text}".encode()).hexdigest()
