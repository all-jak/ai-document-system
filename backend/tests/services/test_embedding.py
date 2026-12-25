import numpy as np
import pytest

from docintel.db.types import EMBEDDING_SIZE
from docintel.services.embedding import LocalEmbedder
from docintel.settings import Settings


@pytest.fixture(scope="module")
def embedder():
    settings = Settings(_env_file=None)
    return LocalEmbedder(settings.embedding_model, settings.model_dir)


def test_vectors_have_the_size_of_the_column_and_unit_length(embedder):
    vectors = embedder.embed(["Invoice from Acme Ltd", "Rechnung"])
    assert [vector.shape for vector in vectors] == [(EMBEDDING_SIZE,)] * 2
    assert np.allclose([np.linalg.norm(vector) for vector in vectors], 1)


def test_the_same_goods_are_close_in_different_languages(embedder):
    question, german, other = embedder.embed(
        ["office chairs", "Ergonomischer Bürostuhl, 4 Stück", "Cloud hosting, monthly fee"]
    )
    assert question @ german > question @ other + 0.2


def test_nothing_to_embed_is_fine(embedder):
    assert embedder.embed([]) == []
