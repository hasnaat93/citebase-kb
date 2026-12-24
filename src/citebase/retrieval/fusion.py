"""Reciprocal rank fusion, k = config.RRF_K (plan 3.5). Owner: retrieval worker."""

from __future__ import annotations

from collections.abc import Sequence

from citebase.config import RRF_K


def rrf(rankings: Sequence[Sequence[str]], k: int = RRF_K) -> dict[str, float]:
    """passage_id -> sum over rankings of 1 / (k + rank), rank from 1. Ties broken by the
    caller with a stable rule (score desc, passage_id asc). A passage missing from a ranking gets
    nothing from it. An id repeated inside one ranking counts once, at its first position."""
    fused: dict[str, float] = {}
    for ranking in rankings:
        seen: set[str] = set()
        rank = 0
        for pid in ranking:
            if pid in seen:
                continue
            seen.add(pid)
            rank += 1
            fused[pid] = fused.get(pid, 0.0) + 1.0 / (k + rank)
    return fused
