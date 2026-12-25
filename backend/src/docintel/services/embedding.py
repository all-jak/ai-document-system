"""Turning text into vectors, with a small multilingual model that runs on the CPU."""

from __future__ import annotations

import threading
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

BATCH = 32


class LocalEmbedder:
    def __init__(self, model: str, folder: Path, threads: int = 2) -> None:
        self.name = model
        self._folder = folder
        self._threads = threads
        self._lock = threading.Lock()
        self._model: TextEmbedding | None = None

    def _load(self) -> TextEmbedding:
        with self._lock:
            if self._model is None:
                self._model = TextEmbedding(
                    self.name, cache_dir=str(self._folder), threads=self._threads
                )
            return self._model

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]:
        """One vector of length 1 per text, so that a dot product is the similarity."""
        if not texts:
            return []
        vectors = self._load().embed(list(texts), batch_size=BATCH)
        return [np.asarray(vector / np.linalg.norm(vector), np.float32) for vector in vectors]
