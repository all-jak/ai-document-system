import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import DataError, IntegrityError, ProgrammingError

from docintel.db.migrate import downgrade, upgrade
from docintel.db.models import (
    Base,
    Chunk,
    DeletedFile,
    Document,
    DocumentPage,
    Event,
    Meaning,
    User,
)
from docintel.db.session import Database
from docintel.db.types import EMBEDDING_SIZE
from docintel.services.texts import for_index

pytestmark = pytest.mark.services


def document(**values):
    defaults = {
        "filename": "a.pdf",
        "kind": "pdf",
        "media_type": "application/pdf",
        "size_bytes": 10,
        "sha256": "0" * 64,
        "storage_key": "a",
    }
    return Document(**defaults | values)


def test_the_migrations_produce_exactly_the_models(session):
    context = MigrationContext.configure(session.connection(), opts={"compare_type": True})
    assert compare_metadata(context, Base.metadata) == []


def test_every_migration_can_be_undone_and_done_again(empty_database_url):
    database = Database(empty_database_url)
    upgrade(empty_database_url)
    downgrade(empty_database_url, "base")
    assert inspect(database.engine).get_table_names() == ["alembic_version"]
    upgrade(empty_database_url)
    with database.session() as session:
        context = MigrationContext.configure(session.connection(), opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []
    database.dispose()


def test_an_error_does_not_repeat_the_values_that_were_sent(session):
    """Errors go into the log, and values can be passwords or the text of documents."""
    with pytest.raises(ProgrammingError) as caught:
        session.execute(text("SELECT :value FROM nowhere"), {"value": "confidential"})
    assert "nowhere" in str(caught.value)
    assert "confidential" not in str(caught.value)


def test_an_error_does_not_repeat_what_the_database_quotes(session):
    session.add(document(filename="confidential.pdf", storage_key="confidential"))
    session.commit()
    session.add(DeletedFile(storage_key="confidential"))
    session.commit()
    session.add(DeletedFile(storage_key="confidential"))
    with pytest.raises(IntegrityError) as twice:
        session.commit()
    session.rollback()
    odd = "confidential" + chr(0)
    session.add(Event(run=1, stage="x", message="x", details={"text": odd}))
    with pytest.raises(DataError) as unstorable:
        session.commit()
    session.rollback()
    assert "pk_deleted_files" in str(twice.value)
    for error in (twice.value, unstorable.value):
        assert "confidential" not in str(error)
        assert "confidential" not in str(error.orig)


def test_deleting_a_document_removes_everything_read_from_it(session):
    item = document()
    session.add(item)
    session.flush()
    page = DocumentPage(document_id=item.id, number=1, source="text", width=1, height=1)
    chunk = Chunk(document_id=item.id, kind="page", page=1, text="Acme", words="'acme':1")
    session.add_all([page, chunk])
    session.commit()
    session.delete(item)
    session.commit()
    assert session.scalars(select(DocumentPage)).all() == []
    assert session.scalars(select(Chunk)).all() == []


def test_ids_sort_by_creation_time(session):
    items = [document(storage_key=str(n)) for n in range(5)]
    for item in items:
        session.add(item)
        session.flush()
    assert [item.id for item in items] == sorted(item.id for item in items)


def test_emails_are_unique_whatever_their_case(session):
    session.add(User(email="Ana@Example.com", name="Ana", role="admin", password_hash="x"))
    session.commit()
    session.add(User(email="ana@example.com", name="Ana", role="admin", password_hash="x"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_an_unknown_status_is_refused_by_the_database(session):
    session.add(document())
    session.commit()
    with pytest.raises(IntegrityError):
        session.execute(text("UPDATE documents SET status = 'lost'"))


def test_similar_vectors_and_words_can_be_searched(session):
    item = document()
    session.add(item)
    session.flush()
    for index, words in enumerate(["ergonomic chair", "network switch"]):
        vector = [0.0] * EMBEDDING_SIZE
        vector[index] = 1.0
        meaning = Meaning(kind="page", digest=words, embedding=vector)
        session.add(meaning)
        session.flush()
        session.add(
            Chunk(
                document_id=item.id,
                kind="page",
                page=index + 1,
                text=words,
                words=for_index(words),
                meaning_id=meaning.id,
            )
        )
    session.commit()
    probe = [0.0] * EMBEDDING_SIZE
    probe[1] = 1.0
    nearest = session.scalars(
        select(Chunk)
        .join(Meaning, Meaning.id == Chunk.meaning_id)
        .order_by(Meaning.embedding.cosine_distance(probe))
    ).first()
    assert nearest.text == "network switch"
    query = text("SELECT text FROM chunks WHERE words @@ '''chair'':*'::tsquery")
    assert session.scalars(query).all() == ["ergonomic chair"]


def test_queries_are_not_compiled_first(session):
    """They would be over before that."""
    assert session.scalar(text("SHOW jit")) == "off"


def test_a_connection_whose_other_end_is_gone_does_not_hold_its_locks_for_hours(session):
    """The server only finds out by asking whether the machine at the other end is still there."""
    allowed = session.scalar(text("SHOW idle_in_transaction_session_timeout"))
    assert allowed == "10min"
    assert session.scalar(text("SHOW tcp_keepalives_idle")) in ("60", "0")
