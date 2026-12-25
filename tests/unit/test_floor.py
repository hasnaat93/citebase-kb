"""Evidence floor: rule, hard bounds, calibration."""

from __future__ import annotations

import itertools

import pytest

from citebase.models.index import FloorParams
from citebase.retrieval import floor as fl
from citebase.retrieval.floor import (
    FLOOR_THRESHOLD,
    calibrate_floor,
    count_passing,
    default_floor,
    evidence_value,
    passes_floor,
)

F = FloorParams(min_relative_bm25=2.0, min_cosine=0.4, min_coverage=0.5, calibrated=True)


def test_lexical_path_needs_bm25_and_coverage() -> None:
    assert evidence_value(F, 4.0, 0.0, 0.5) == 1.0  # exactly at both minimums (bm25 is 2x)
    assert passes_floor(F, 2.0, 0.0, 0.5)
    assert not passes_floor(F, 2.0, 0.0, 0.49)  # strong match but under half the words
    assert not passes_floor(F, 1.99, 0.0, 1.0)  # all words, weak score
    assert evidence_value(F, 1.0, 0.0, 1.0) == 0.5
    assert evidence_value(F, 10.0, 0.0, 0.25) == 0.5  # the weaker signal limits it


def test_semantic_path_needs_only_cosine() -> None:
    assert passes_floor(F, 0.0, 0.4, 0.0)
    assert not passes_floor(F, 0.0, 0.39, 0.0)
    assert evidence_value(F, 0.0, 0.8, 0.0) == 2.0


def test_evidence_is_the_best_of_the_two_paths_in_multiples_of_the_floor() -> None:
    assert evidence_value(F, 3.0, 0.6, 0.5) == 1.5
    assert FLOOR_THRESHOLD == 1.0


def test_passes_agrees_with_evidence_everywhere() -> None:
    grid = itertools.product(
        (0.0, 0.5, 1.9, 2.0, 7.0), (0.0, 0.1, 0.39, 0.4, 0.9), (0.0, 0.3, 0.5, 1.0)
    )
    for bm25, cosine, coverage in grid:
        assert passes_floor(F, bm25, cosine, coverage) == (
            evidence_value(F, bm25, cosine, coverage) >= FLOOR_THRESHOLD
        )


@pytest.mark.parametrize(
    "params",
    [
        FloorParams(),  # the model's zero defaults
        FloorParams(min_relative_bm25=0.0, min_cosine=0.0, min_coverage=0.0, calibrated=True),
        FloorParams(min_relative_bm25=1e-9, min_cosine=1e-9, min_coverage=1e-9, calibrated=True),
        default_floor(),
        F,
    ],
)
def test_a_query_without_any_signal_never_passes(params: FloorParams) -> None:
    """Canary invariant: unknown or random tokens give bm25 0, cosine 0 and coverage 0."""
    assert evidence_value(params, 0.0, 0.0, 0.0) == 0.0
    assert not passes_floor(params, 0.0, 0.0, 0.0)
    assert not passes_floor(params, 0.0, 0.0, 1.0)  # coverage alone is nothing
    assert not passes_floor(params, 5.0, 0.0, 0.0)  # bm25 alone is nothing
    assert not passes_floor(params, -1.0, -1.0, -1.0)


def test_hard_lower_bounds_beat_a_lax_stored_floor() -> None:
    lax = FloorParams(min_relative_bm25=0.0, min_cosine=0.0, min_coverage=0.0, calibrated=True)
    assert not passes_floor(lax, fl.ABS_MIN_RELATIVE_BM25 / 2, 0.0, 1.0)
    assert not passes_floor(lax, 0.0, fl.ABS_MIN_COSINE / 2, 0.0)
    assert passes_floor(lax, fl.ABS_MIN_RELATIVE_BM25, 0.0, fl.ABS_MIN_COVERAGE)
    assert fl.effective_minimums(lax) == (
        fl.ABS_MIN_RELATIVE_BM25,
        fl.ABS_MIN_COSINE,
        fl.ABS_MIN_COVERAGE,
    )


def test_default_floor_is_explicit_and_uncalibrated() -> None:
    for method in ("ngram", "lsa"):
        d = default_floor(method)
        assert d.calibrated is False
        assert d.min_relative_bm25 == fl.DEFAULT_MIN_RELATIVE_BM25
        assert d.min_cosine == fl.DEFAULT_MIN_COSINE[method]
        assert d.min_coverage == 0.5
    assert default_floor() == default_floor("ngram")


# ---------------------------------------------------------------- calibration
ANSWERABLE = [
    (6.0, 0.30, 0.8),  # lexical
    (3.0, 0.20, 0.6),  # lexical, weakest bm25
    (4.0, 0.50, 0.5),  # lexical, also strong on cosine
    (1.5, 0.35, 0.2),  # paraphrase: few shared words, passes on cosine only
    (0.0, 0.45, 0.0),  # paraphrase with no shared word
]
UNANSWERABLE = [(0.8, 0.30, 0.3), (2.0, 0.28, 0.25), (0.0, 0.1, 0.0)]


def test_calibration_keeps_every_answerable_question() -> None:
    cal = calibrate_floor(ANSWERABLE, UNANSWERABLE)
    assert cal.calibrated is True
    assert count_passing(cal, ANSWERABLE) == len(ANSWERABLE)


def test_calibration_thresholds_are_the_largest_that_keep_them() -> None:
    cal = calibrate_floor(ANSWERABLE, UNANSWERABLE)
    # cosine-only questions are (0.35) and (0.45): the smaller one sets min_cosine
    assert cal.min_cosine == pytest.approx(0.35)
    # the lexical path stands alone: the weakest of all three lexical questions sets it, also
    # the one (4.0, 0.50) that the cosine path would keep as well
    assert cal.min_relative_bm25 == pytest.approx(3.0)
    # raising either threshold by a hair loses a question
    for bump in (
        cal.model_copy(update={"min_cosine": cal.min_cosine + 1e-3}),
        cal.model_copy(update={"min_relative_bm25": cal.min_relative_bm25 + 1e-3}),
    ):
        assert count_passing(bump, ANSWERABLE) < len(ANSWERABLE)


def test_calibration_rounds_down_so_the_boundary_question_passes() -> None:
    values = [(2.1234567891, 0.0, 0.9), (0.0, 0.3333339, 0.1)]
    cal = calibrate_floor(values, [])
    assert cal.min_relative_bm25 <= 2.1234567891 and cal.min_relative_bm25 > 2.123455
    assert cal.min_cosine <= 0.3333339 and cal.min_cosine > 0.33333
    assert count_passing(cal, values) == 2


def test_cosine_path_is_opened_only_above_weak_unanswerable_questions() -> None:
    lexical_only = [(5.0, 0.1, 0.9), (4.0, 0.2, 0.7)]
    cal = calibrate_floor(lexical_only, UNANSWERABLE)
    # unanswerable questions with coverage < 0.5 reached cosine 0.30 and 0.28 and 0.1
    assert cal.min_cosine > 0.30
    weak = [t for t in UNANSWERABLE if t[2] < 0.5]
    assert count_passing(cal, weak) == 0
    assert count_passing(cal, lexical_only) == 2
    # with nothing to compare against the path is off
    assert calibrate_floor(lexical_only, []).min_cosine == fl.SEMANTIC_OFF
    assert not passes_floor(calibrate_floor(lexical_only, []), 0.0, 1.0, 0.0)


def test_unanswerable_questions_never_lower_a_minimum() -> None:
    with_u = calibrate_floor(ANSWERABLE, UNANSWERABLE)
    without = calibrate_floor(ANSWERABLE, [])
    assert with_u == without


def test_empty_answerable_gives_the_default_floor() -> None:
    assert calibrate_floor([], UNANSWERABLE) == default_floor()
    assert calibrate_floor([], [], "lsa") == default_floor("lsa")


def test_calibration_never_goes_below_the_hard_bounds() -> None:
    zero_cosine = [(0.0, 0.0, 0.0), (5.0, 0.0, 0.9)]
    cal = calibrate_floor(zero_cosine, [])
    assert cal.min_cosine >= fl.ABS_MIN_COSINE and cal.min_relative_bm25 >= fl.ABS_MIN_RELATIVE_BM25
    # the impossible question is not kept, and count_passing says so
    assert count_passing(cal, zero_cosine) == 1
    assert not passes_floor(cal, 0.0, 0.0, 0.0)


def test_calibration_is_deterministic() -> None:
    assert calibrate_floor(ANSWERABLE, UNANSWERABLE) == calibrate_floor(
        list(reversed(ANSWERABLE)), list(reversed(UNANSWERABLE))
    )


def test_the_lexical_minimum_does_not_depend_on_what_cosine_rescues() -> None:
    """A dev question that cosine would keep anyway still sets the lexical minimum, so a keyword
    query (high relative score, low cosine) is judged by the same number."""
    values = [(0.6, 0.9, 1.0), (0.2, 0.9, 1.0), (0.0, 0.5, 0.0)]
    assert calibrate_floor(values, []).min_relative_bm25 == pytest.approx(0.2)
