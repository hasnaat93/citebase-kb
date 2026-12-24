"""Evidence floor (plan 3.5). Owner: retrieval worker.

NOTE for the owner: RRF scores are rank-based, so a floor on the fused score alone cannot tell
strong evidence from weak. Define `evidence` (the quantity compared with FloorParams) from
signals that carry strength, for example top BM25 score and top vector cosine, plus the 50 percent
content-word coverage test on the top passage, and document the exact rule in this docstring.
A failing query returns the constant not-found response (models.search.SearchResponse invariant).
"""

from __future__ import annotations

from citebase.models.index import FloorParams


def passes_floor(floor: FloorParams, top_bm25: float, top_cosine: float, coverage: float) -> bool:
    raise NotImplementedError


def calibrate_floor(
    answerable: list[tuple[float, float, float]],
    unanswerable: list[tuple[float, float, float]],
) -> FloorParams:
    """Inputs are (top_bm25, top_cosine, coverage) per dev question. Largest thresholds that keep
    every answerable dev question; then report (elsewhere) how many unanswerable ones it rejects."""
    raise NotImplementedError
