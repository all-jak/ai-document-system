"""The model that knows what texts mean may be missing, for example because it could not be
downloaded. Everything else goes on, and what is stored can be found by its words."""

import pytest

from docintel.db.types import JobKind, JobStatus
from docintel.services import documents, reviews
from docintel.services.meanings import NoMeanings
from docintel.services.search import Filters, search
from tests.support.bench import WordHashes
from tests.support.files import invoice_pdf, text_pdf

pytestmark = pytest.mark.services


class NoModel(WordHashes):
    def embed(self, texts):
        raise NoMeanings


@pytest.fixture
def without(make_bench):
    bench = make_bench(max_attempts=1)
    bench.runtime.embedder = NoModel()
    return bench


def found(bench, query):
    return [hit.filename for hit in search(bench.runtime, query, Filters()).hits]


def test_pages_and_invoices_are_found_by_their_words(without):
    without.process("letter.pdf", text_pdf(["Dear partner,", "our office is closed."]))
    document_id = without.process("march.pdf", invoice_pdf(3))
    [record] = without.records(document_id)
    assert found(without, "closed office") == ["letter.pdf"]
    assert found(without, record.invoice_number) == ["march.pdf"]


def test_the_history_says_what_is_missing_and_it_can_be_made_up_for(without):
    document_id = without.process("letter.pdf", text_pdf(["Dear partner,"]))
    [job] = without.jobs(document_id, JobKind.INDEX)
    assert (job.status, job.error_code) == (JobStatus.FAILED, "no_search_model")
    assert without.document(document_id).indexed_at is None
    assert "found by its words only" in without.events(document_id)[-1].message

    without.runtime.embedder = WordHashes()
    documents.reprocess(without.runtime, document_id, "failed")
    without.run()
    assert without.document(document_id).indexed_at
    assert found(without, "partner") == ["letter.pdf"]


def test_an_invoice_can_be_corrected_and_is_found_by_the_new_value(without):
    document_id = without.process("march.pdf", invoice_pdf(3))
    [record] = without.records(document_id)
    reviews.correct(without.runtime, record.id, record.version, {"invoice_number": "OAK-9001"})
    assert found(without, "OAK-9001") == ["march.pdf"]
