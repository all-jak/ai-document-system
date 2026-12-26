import numpy as np
import pytest

from docintel.db.types import EMBEDDING_SIZE
from docintel.services import embedding
from docintel.services.embedding import LocalEmbedder
from docintel.services.meanings import NoMeanings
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


def test_a_model_that_cannot_be_loaded_is_not_asked_for_all_the_time(monkeypatch, tmp_path):
    """Each attempt to download it may take a minute."""
    attempts = []

    def load(*_, **__):
        attempts.append(1)
        raise ValueError("could not be downloaded")

    monkeypatch.setattr(embedding, "TextEmbedding", load)
    missing = LocalEmbedder("a-model", tmp_path)
    for _ in range(3):
        with pytest.raises(NoMeanings):
            missing.embed(["Invoice"])
    assert len(attempts) == 1
    monkeypatch.setattr(embedding, "TRY_AGAIN_AFTER", 0)
    with pytest.raises(NoMeanings):
        missing.embed(["Invoice"])
    assert len(attempts) == 2


def test_nothing_to_embed_is_fine(embedder):
    assert embedder.embed([]) == []
