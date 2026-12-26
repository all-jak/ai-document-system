"""Turning text into vectors, with a small multilingual model that runs on the CPU."""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

from docintel.services.meanings import NoMeanings

BATCH = 32
TRY_AGAIN_AFTER = 60.0
"""Seconds to wait after the model could not be loaded. A download that fails can take as long,
and everybody who searches would wait for it."""


class LocalEmbedder:
    def __init__(self, model: str, folder: Path, threads: int = 2) -> None:
        self.name = model
        self._folder = folder
        self._threads = threads
        self._lock = threading.Lock()
        self._model: TextEmbedding | None = None
        self._failed: tuple[float, Exception] | None = None

    def _load(self) -> TextEmbedding:
        with self._lock:
            if self._model is None:
                if self._failed and time.monotonic() - self._failed[0] < TRY_AGAIN_AFTER:
                    raise NoMeanings from self._failed[1]
                try:
                    self._model = TextEmbedding(
                        self.name, cache_dir=str(self._folder), threads=self._threads
                    )
                except Exception as error:
                    self._failed = time.monotonic(), error
                    raise NoMeanings from error
            return self._model

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]:
        """One vector of length 1 per text, so that a dot product is the similarity.

        ``NoMeanings`` is raised when the model can't be loaded.
        """
        if not texts:
            return []
        vectors = self._load().embed(list(texts), batch_size=BATCH)
        return [np.asarray(vector / np.linalg.norm(vector), np.float32) for vector in vectors]
