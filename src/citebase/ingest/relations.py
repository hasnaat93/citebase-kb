"""Supersession, outdated and conflict candidates, computed per role (plan 3.5, AC11).

Owner: ingest worker. Heuristic that proposes candidates for human review, not a classifier.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

from citebase.models.docs import Chunk, DocRecord
from citebase.models.index import Relations

# row-normalised vectors for the given chunks, same order: shape (n_chunks, d)
VectorFn = Callable[[Sequence[Chunk]], np.ndarray]


def compute_relations(
    docs: Sequence[DocRecord],
    chunks: Sequence[Chunk],
    vectors: np.ndarray,
    *,
    cosine_min: float | None = None,
    min_shared_topic_terms: int | None = None,
    as_of: str | None = None,
) -> Relations:
    """(1) declared pointers; (2) same Family, higher Version or later Effective from marks the
    older superseded when no pointer exists (rule, no threshold); (3) outdated = Effective to
    before as_of and no successor; (4) conflict candidates: pairs of non-superseded chunks from
    different documents with cosine >= cosine_min whose extracted (number, unit) sets differ and
    where neither text mentions the other document id or title (look-alike). The vectors passed in
    must be built with config.RELATIONS_VECTOR_METHOD, not the search vector method. Uses only the
    documents and chunks passed in (the role's visible set). Thresholds default to
    config.CONFLICT_COSINE_MIN and friends; None there means 'untuned' and raises."""
    raise NotImplementedError
