"""What the search gets to know about invoices."""

from datetime import timedelta
from uuid import uuid4

import numpy as np
import pytest
from sqlalchemy import func, select, update

from docintel.db.models import Chunk, Document, Meaning, Record, RecordLine
from docintel.db.types import EMBEDDING_SIZE, ChunkKind
from docintel.domain.invoice import DocumentType
from docintel.services.indexing import forget_unused, page_chunks, record_chunks

pytestmark = pytest.mark.services


class Embedder:
    """Remembers what it was asked for."""

    def __init__(self, name="small"):
        self.name = name
        self.asked = []

    def embed(self, texts):
        self.asked += texts
        return [np.full(EMBEDDING_SIZE, len(text), np.float32) for text in texts]


def invoice(*goods, document_type=DocumentType.INVOICE):
    return Record(
        id=uuid4(),
        document_id=uuid4(),
        first_page=1,
        last_page=1,
        document_type=document_type,
        supplier_name="Acme Ltd",
        lines=[RecordLine(position=n, description=one) for n, one in enumerate(goods)],
    )


def found_by(session, chunks, kind=ChunkKind.TOPIC):
    """The texts that can be found by their meaning, and the vector of each."""
    return [
        (chunk.text, session.get_one(Meaning, chunk.meaning_id).embedding[0])
        for chunk in chunks
        if chunk.kind is kind and chunk.meaning_id
    ]


def test_each_thing_that_was_bought_can_be_found_by_itself(session):
    chunks = record_chunks(session, Embedder(), [invoice("Gloves", None, "Ink", "Gloves")])
    assert found_by(session, chunks) == [("Gloves", 6), ("Ink", 3)]
    [whole] = [chunk for chunk in chunks if chunk.kind is ChunkKind.RECORD]
    assert whole.text.endswith("\nGloves; Ink")
    assert whole.meaning_id is None


def test_a_thing_on_many_invoices_is_looked_at_and_kept_once(session):
    embedder = Embedder()
    first = record_chunks(session, embedder, [invoice("Gloves"), invoice("Ink", "Gloves")])
    later = record_chunks(session, embedder, [invoice("Gloves")])
    assert sorted(embedder.asked) == ["Gloves", "Ink"]
    assert found_by(session, first) == [("Gloves", 6), ("Ink", 3), ("Gloves", 6)]
    assert found_by(session, later) == [("Gloves", 6)]
    assert session.scalar(select(func.count()).select_from(Meaning)) == 2


def test_two_workers_that_meet_the_same_thing_agree(session, database):
    class Slower(Embedder):
        """By the time it is done, another worker has met the same thing."""

        def embed(self, texts):
            with database.session() as other, other.begin():
                record_chunks(other, Embedder(), [invoice("Ink", "Gloves")])
            return super().embed(texts)

    chunks = record_chunks(session, Slower(), [invoice("Gloves", "Paper")])
    session.commit()
    assert found_by(session, chunks) == [("Gloves", 6), ("Paper", 5)]
    assert session.scalar(select(func.count()).select_from(Meaning)) == 3


def test_another_model_has_to_look_for_itself(session):
    record_chunks(session, Embedder("small"), [invoice("Gloves")])
    larger = Embedder("large")
    record_chunks(session, larger, [invoice("Gloves")])
    assert larger.asked == ["Gloves"]


def test_an_invoice_whose_goods_are_not_known_is_about_its_supplier(session):
    chunks = record_chunks(session, Embedder(), [invoice()])
    assert found_by(session, chunks) == [("Acme Ltd", 8)]


def test_rows_of_a_ledger_are_found_by_their_words_only(session):
    embedder = Embedder()
    row = invoice(document_type=DocumentType.LEDGER_ENTRY)
    [chunk] = record_chunks(session, embedder, [row])
    assert (chunk.kind, chunk.meaning_id, embedder.asked) == (ChunkKind.RECORD, None, [])


def test_pages_of_invoices_are_found_by_their_words_only(session):
    embedder = Embedder()
    pieces = [(1, "Invoice 7"), (2, "We are moving"), (2, "to Lisbon"), (3, "Invoice 8")]
    chunks = page_chunks(session, embedder, uuid4(), pieces, {1, 3})
    assert [(chunk.page, chunk.text) for chunk in chunks] == pieces
    assert found_by(session, chunks, ChunkKind.PAGE) == [("We are moving", 13), ("to Lisbon", 9)]


def test_what_no_text_means_any_more_is_forgotten_after_a_day(session):
    document = Document(
        filename="a.pdf", kind="pdf", media_type="x", size_bytes=1, sha256="0", storage_key="a"
    )
    session.add(document)
    session.flush()
    pieces = [(1, "in use"), (2, "from a deleted document")]
    kept, _ = page_chunks(session, Embedder(), document.id, pieces, set())
    session.add(kept)
    session.flush()
    session.execute(update(Meaning).values(created_at=func.now() - timedelta(days=2)))
    page_chunks(session, Embedder(), document.id, [(3, "just met, about to be used")], set())
    assert forget_unused(session) == 1
    left = {meaning.embedding[0] for meaning in session.scalars(select(Meaning))}
    assert left == {len("in use"), len("just met, about to be used")}
    assert session.scalars(select(Chunk.meaning_id)).all() == [kept.meaning_id]
