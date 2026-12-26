"""Going on without the model that knows what texts mean.

It has to be downloaded once, which can fail. Texts can still be found by their words then.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

import numpy as np
import structlog

if TYPE_CHECKING:
    from docintel.runtime import Embedder

log = structlog.get_logger(__name__)


class NoMeanings(Exception):
    """The model can't be used."""


class IfPossible:
    """An embedder that has no vectors to offer when the model can't be used."""

    def __init__(self, embedder: Embedder) -> None:
        self._embedder = embedder
        self.name = embedder.name
        self.problem: NoMeanings | None = None

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]:
        if self.problem:
            return []
        try:
            return self._embedder.embed(texts)
        except NoMeanings as error:
            log.warning("no_search_model", because=repr(error.__cause__))
            self.problem = error
            return []
