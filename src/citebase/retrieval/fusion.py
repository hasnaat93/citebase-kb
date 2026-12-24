"""Reciprocal rank fusion, k = config.RRF_K (plan 3.5). Owner: retrieval worker."""

from __future__ import annotations

from collections.abc import Sequence

from citebase.config import RRF_K


def rrf(rankings: Sequence[Sequence[str]], k: int = RRF_K) -> dict[str, float]:
    """passage_id -> sum over rankings of 1 / (k + rank), rank from 1. Ties broken by the
    caller with a stable rule (score desc, passage_id asc)."""
    raise NotImplementedError
