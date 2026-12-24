"""Build the Explanation payload for a hit (plan 3.10). Owner: retrieval worker."""

from __future__ import annotations

from citebase.config import RRF_K
from citebase.index_store import RoleIndex
from citebase.models.search import Explanation, FusionDetail, VectorDetail, principal_for
from citebase.retrieval.acl import assert_visible
from citebase.retrieval.ranking import Signals, candidate_chunks, compute_signals


def explanation_from_signals(
    index: RoleIndex, query: str, signals: Signals, passage_id: str
) -> Explanation:
    """Per-term BM25 contributions (they sum to the BM25 score), the vector cosine and rank, and
    the fusion arithmetic. Ranks are among the same candidates as the search that made them."""
    bm25_score, terms = index.bm25.explain(query, passage_id)
    bm25_rank = signals.bm25_rank.get(passage_id)
    vector_rank = signals.vector_rank.get(passage_id)
    rrf_terms = tuple(1.0 / (RRF_K + rank) for rank in (bm25_rank, vector_rank) if rank is not None)
    return Explanation(
        bm25_terms=tuple(terms),
        bm25_score=bm25_score,
        vector=VectorDetail(
            method=index.vectors.method,
            cosine=signals.cosine.get(passage_id, 0.0),
            rank=vector_rank,
        ),
        fusion=FusionDetail(
            bm25_rank=bm25_rank,
            vector_rank=vector_rank,
            rrf_terms=rrf_terms,
            rrf_k=RRF_K,
            score=signals.fused.get(passage_id, 0.0),
        ),
    )


def explain_hit(
    index: RoleIndex, query: str, passage_id: str, *, include_superseded: bool = False
) -> Explanation:
    """Explanation for one passage of this role's index, ranked among the default candidates."""
    chunks = candidate_chunks(index, include_superseded)
    assert_visible(principal_for(index.role), chunks)
    if passage_id not in {c.passage_id for c in chunks}:
        raise KeyError("passage is not a candidate")
    signals = compute_signals(index, query, chunks)
    return explanation_from_signals(index, query, signals, passage_id)
