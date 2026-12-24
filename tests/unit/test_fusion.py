"""Reciprocal rank fusion (plan 3.5)."""

from __future__ import annotations

import pytest

from citebase.config import RRF_K
from citebase.retrieval.fusion import rrf


def test_k_is_60() -> None:
    assert RRF_K == 60


def test_arithmetic_by_hand() -> None:
    fused = rrf([["a", "b", "c"], ["b", "a", "d"]])
    assert fused["a"] == pytest.approx(1 / 61 + 1 / 62)
    assert fused["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert fused["c"] == pytest.approx(1 / 63)
    assert fused["d"] == pytest.approx(1 / 63)
    assert fused["a"] == fused["b"]  # exact tie: the caller breaks it by passage id
    assert fused["a"] > fused["c"]


def test_a_passage_missing_from_a_ranking_gets_nothing_from_it() -> None:
    fused = rrf([["a"], ["b"]])
    assert fused == {"a": 1 / 61, "b": 1 / 61}


def test_single_and_empty_rankings() -> None:
    assert rrf([["x", "y"]]) == {"x": 1 / 61, "y": 1 / 62}
    assert rrf([]) == {}
    assert rrf([[], []]) == {}


def test_custom_k() -> None:
    assert rrf([["a", "b"]], k=1) == {"a": 1 / 2, "b": 1 / 3}


def test_agreement_beats_a_single_first_place() -> None:
    fused = rrf([["top", "both"], ["other", "both"]])
    assert fused["both"] > fused["top"]  # 1/62 + 1/62 > 1/61


def test_repeat_inside_one_ranking_counts_once_at_its_first_position() -> None:
    assert rrf([["a", "b", "a"]]) == {"a": 1 / 61, "b": 1 / 62}
