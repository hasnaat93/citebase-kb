"""Lexical-statistical vectors (plan 3.5). NOT neural embeddings; say so wherever they appear.

Owner: retrieval worker. Two methods, both pure numpy, fitted per role index on that role's
visible chunks only:
  lsa    TF-IDF then truncated SVD (dims in config.LSA_DIMS_CANDIDATES); queries are folded in.
  ngram  hashed character 3 to 5 gram TF-IDF (config.HASH_BUCKETS), sparse numpy, cosine.
save()/load() use numpy arrays only (no pickle) in vec.npz; the file records which method it is.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from citebase.config import VectorMethod
from citebase.models.docs import Chunk


class VectorIndex(ABC):
    method: VectorMethod
    passage_ids: list[str]

    @abstractmethod
    def cosine(self, query: str) -> np.ndarray:
        """Cosine of the query to every chunk, aligned with passage_ids. All zeros if the query
        has no known terms (an unknown word must not match anything)."""

    @abstractmethod
    def chunk_matrix(self) -> np.ndarray:
        """Row-normalised chunk vectors, shape (n_chunks, d), for conflict detection."""

    @abstractmethod
    def save(self, path: Path) -> None: ...

    @classmethod
    def load(cls, path: Path) -> VectorIndex:
        """Dispatch on the method stored in the file."""
        raise NotImplementedError


def fit_vectors(chunks: Sequence[Chunk], method: VectorMethod, dims: int = 128) -> VectorIndex:
    raise NotImplementedError
