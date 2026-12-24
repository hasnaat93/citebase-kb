"""BM25, own code (plan 3.5, AC3). Owner: retrieval worker.

k1 = config.BM25_K1, b = config.BM25_B, idf = ln(1 + (N - df + 0.5) / (df + 0.5)); N, df and
avgdl come from the chunks given to build() and nothing else. to_dict()/from_dict() are the
bm25.json contract: plain JSON types only, deterministic key order.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from citebase.models.docs import Chunk
from citebase.models.search import TermContribution


class Bm25Index:
    @classmethod
    def build(cls, chunks: Sequence[Chunk]) -> Bm25Index:
        raise NotImplementedError

    def score(self, query: str, candidate_ids: Iterable[str] | None = None) -> dict[str, float]:
        """passage_id -> score, only for chunks with a non-zero score among the candidates."""
        raise NotImplementedError

    def explain(self, query: str, passage_id: str) -> tuple[float, list[TermContribution]]:
        """Score and per-term contributions; contributions sum to the score (within 1e-9)."""
        raise NotImplementedError

    def to_dict(self) -> dict[str, Any]:
        raise NotImplementedError

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Bm25Index:
        raise NotImplementedError
