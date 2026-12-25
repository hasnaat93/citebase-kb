"""Candidates, signals and rankings for one query on one role index.

Shared by search (the response), explain (the "why this ranked" payload) and the evals, so all
three see the same numbers. Nothing here loads files or looks at another role.

Scores are rounded to 6 decimals BEFORE they are compared, and ties are broken by passage_id
ascending. That keeps the order stable against last-digit noise (for example from the SVD on
another platform), which the byte-equality tests (AC5) depend on.
"""

from __future__ import annotations

from dataclasses import dataclass

from citebase.config import RRF_K, SearchMode
from citebase.index_store import RoleIndex
from citebase.models.docs import Chunk
from citebase.models.index import FloorParams
from citebase.retrieval.floor import effective_minimums
from citebase.retrieval.fusion import rrf
from citebase.retrieval.tokenize import content_words, tokenize

RANK_DEPTH = 10  # strip length; also the largest k the API allows
SCORE_DP = 6


def excluded_doc_ids(index: RoleIndex, include_superseded: bool) -> set[str]:
    """Draft documents (document status) and, unless asked for, superseded ones (the role's own
    relations, so an undeclared supersession found by rule counts too)."""
    out = {d for d, rec in index.docs.items() if rec.control.status == "draft"}
    if not include_superseded:
        out |= {link.old_doc for link in index.relations.superseded}
    return out


def candidate_chunks(index: RoleIndex, include_superseded: bool) -> list[Chunk]:
    excluded = excluded_doc_ids(index, include_superseded)
    return [c for c in index.chunks if c.doc_id not in excluded]


def _rank_of(scores: dict[str, float]) -> dict[str, int]:
    ordered = sorted(scores, key=lambda p: (-scores[p], p))
    return {pid: i + 1 for i, pid in enumerate(ordered)}


@dataclass(frozen=True)
class Signals:
    terms: tuple[str, ...]  # distinct content words of the query
    ceiling: float  # best BM25 score the terms allow in this role's index (bm25.ceiling)
    known_fraction: float  # share of them that occur anywhere in the role's vocabulary
    bm25: dict[str, float]  # candidates with a positive score
    cosine: dict[str, float]  # every candidate
    bm25_rank: dict[str, int]
    vector_rank: dict[str, int]  # only candidates with a positive cosine
    fused: dict[str, float]  # RRF of the two rankings

    def score(self, mode: SearchMode, passage_id: str) -> float:
        if mode == "bm25":
            return self.bm25.get(passage_id, 0.0)
        if mode == "vector":
            return self.cosine.get(passage_id, 0.0)
        return self.fused.get(passage_id, 0.0)

    def ranked(self, mode: SearchMode) -> list[str]:
        """Passage ids in the mode's order, best first. Only passages the mode scored."""
        if mode == "bm25":
            table = self.bm25
        elif mode == "vector":
            table = {p: s for p, s in self.cosine.items() if s > 0.0}
        else:
            table = self.fused
        return sorted(table, key=lambda p: (-table[p], p))


def compute_signals(index: RoleIndex, query: str, chunks: list[Chunk]) -> Signals:
    """BM25, vector cosine and RRF for the given candidate chunks (already ACL-checked by the
    caller). BM25 statistics are the role index's, computed from its visible set."""
    terms = tuple(content_words(query))
    known = sum(1 for t in terms if index.bm25.has_term(t))
    known_fraction = known / len(terms) if terms else 0.0
    ceiling = index.bm25.ceiling(terms)
    ids = [c.passage_id for c in chunks]
    wanted = set(ids)
    bm25 = {
        pid: round(score, SCORE_DP)
        for pid, score in index.bm25.score(query, ids).items()
        if round(score, SCORE_DP) > 0.0
    }
    cosine_all = index.vectors.cosine(query)
    cosine = {
        pid: round(float(value), SCORE_DP) + 0.0
        for pid, value in zip(index.vectors.passage_ids, cosine_all, strict=True)
        if pid in wanted
    }
    bm25_rank = _rank_of(bm25)
    vector_rank = _rank_of({p: s for p, s in cosine.items() if s > 0.0})
    fused = {
        pid: round(score, SCORE_DP)
        for pid, score in rrf(
            [
                sorted(bm25_rank, key=bm25_rank.__getitem__),
                sorted(vector_rank, key=vector_rank.__getitem__),
            ],
            RRF_K,
        ).items()
    }
    return Signals(terms, ceiling, known_fraction, bm25, cosine, bm25_rank, vector_rank, fused)


def passage_coverage(terms: tuple[str, ...], text: str) -> float:
    """Share of the query's distinct content words that occur in the passage."""
    if not terms:
        return 0.0
    present = set(tokenize(text))
    return sum(1 for t in terms if t in present) / len(terms)


def gate_triple(floor: FloorParams, signals: Signals, chunk: Chunk) -> tuple[float, float, float]:
    """(relative bm25, gated cosine, coverage) for one passage: the inputs of retrieval.floor.
    Relative bm25 is the passage's score divided by the best score the query's terms allow in
    this role's index, so it does not grow with the number of query words. The cosine
    is zeroed when too few of the query's words are known to the role's vocabulary, so a query
    of unknown or random tokens cannot pass through hashed n-gram overlap."""
    _, _, min_coverage = effective_minimums(floor)
    cosine = signals.cosine.get(chunk.passage_id, 0.0)
    if signals.known_fraction < min_coverage:
        cosine = 0.0
    relative = signals.bm25.get(chunk.passage_id, 0.0) / signals.ceiling if signals.ceiling else 0.0
    return (
        relative,
        cosine,
        passage_coverage(signals.terms, chunk.text),
    )


def judge_ranked(
    floor: FloorParams, signals: Signals, by_id: dict[str, Chunk], mode: SearchMode
) -> list[tuple[str, tuple[float, float, float]]]:
    """The passages the gate looks at, best first: every passage the mode ranked, each with its
    gate_triple. search() decides from exactly this list (a passage is listed if its triple
    passes, and the response is not-found if none does). The whole ranking is judged, not its
    top RANK_DEPTH, so a role with more documents cannot push the one passage that passes out
    of the judged set."""
    return [(pid, gate_triple(floor, signals, by_id[pid])) for pid in signals.ranked(mode)]


def judged_triples(
    index: RoleIndex,
    query: str,
    *,
    mode: SearchMode | None = None,
    include_superseded: bool = False,
) -> list[tuple[str, tuple[float, float, float]]]:
    """What search() would judge for this query on this index, without the ACL assertion and the
    response: (passage_id, (bm25, gated cosine, coverage)) in ranking order. Evals use it to
    collect calibration inputs (see retrieval.floor.calibrate_floor)."""
    chunks = candidate_chunks(index, include_superseded)
    signals = compute_signals(index, query, chunks)
    return judge_ranked(
        index.meta.floor,
        signals,
        {c.passage_id: c for c in chunks},
        mode or index.meta.default_mode,
    )
