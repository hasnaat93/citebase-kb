"""Evidence floor.

WHY NOT THE FUSED SCORE. RRF scores are rank-based: the best passage for a nonsense query gets
the same 1/(k+1) as the best passage for a perfect query. A floor on the fused score cannot tell
strong evidence from weak, so the floor judges a separate `evidence` value built from three
signals that do carry strength. All three are computed for the same passage, whatever the search
mode is:

  relative  the passage's BM25 score divided by the best score the query's terms allow in the
            role's index (bm25.Bm25Index.ceiling: every term at idf * (k1 + 1); a term the index
            has never seen counts with the idf of a term in no passage). It is a number between
            0 and 1 that does not depend on how many words the query has, so a one-word query
            and a full question are judged by the same rule. 0 if no query term occurs in it.
  cosine    the passage's vector cosine, but forced to 0 when fewer than `min_coverage` of the
            query's content words occur anywhere in the role's vocabulary (see search/ranking:
            this is what keeps a made-up or random token from matching through hashed n-grams)
  coverage  share of the query's distinct content words (retrieval.tokenize.content_words) that
            occur in the passage. Words the index has never seen stay in the denominator. A query
            with no content word has coverage 0.

THE RULE. With the stored FloorParams (min_relative_bm25, min_cosine, min_coverage,
min_semantic_relative):

  lexical   = min(relative / min_relative_bm25, coverage / min_coverage)
  semantic  = cosine / min_cosine, but 0 when relative < min_semantic_relative
  evidence  = round(max(lexical, semantic), 6)
  passes    = evidence >= FLOOR_THRESHOLD   (1.0)

So a passage passes if it matches the query words well enough (enough of the best possible score
AND at least half of the content words), or if its vector cosine is high enough on a query whose
words the index knows and the passage has some lexical support (a relative score of at least
min_semantic_relative: a cosine alone is not evidence, because hashed n-grams link unrelated
words). Evidence is in "multiples of the floor", so the threshold is the same
constant 1.0 for every role and query (it is drawn as the dashed "floor" line) and never depends
on the query.

ONE FLOOR FOR EVERY ROLE. The three minimums are the same for all four roles: they are
calibrated once, on the dev questions of all roles together (retrieval.evaluate), and every
role's meta.json stores the same numbers. What stays per role is the index statistics (idf,
average length, vocabulary) that the three signals are computed from, so a role never sees a
number that was influenced by a document it may not read. Because the rule is the same, a role
that sees all the passages of a narrower role gets nearly the same evidence for them; the
remaining difference comes from the role's own statistics, and tests/integration/
test_floor_roles.py counts how often it matters.

HARD LOWER BOUNDS. Whatever is stored, the effective minimums are never below
ABS_MIN_RELATIVE_BM25, ABS_MIN_COSINE and ABS_MIN_COVERAGE, and a zero signal never passes.
Together with the vocabulary rule above, a query made only of tokens the index has never seen has
relative 0, coverage 0 and cosine 0, so its evidence is 0 for any stored values (the canary
invariant, AC6a).

UNCALIBRATED DEFAULTS. default_floor(method) is used when no calibration exists
(FloorParams.calibrated False). Its numbers are guesses, not measurements.

A failing query returns the constant not-found response (models.search.SearchResponse
invariant), assembled in retrieval/search.py.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from citebase.config import FLOOR_MIN_COVERAGE, VectorMethod
from citebase.models.index import FloorParams

FLOOR_THRESHOLD = 1.0
ABS_MIN_RELATIVE_BM25 = 0.02
ABS_MIN_COSINE = 0.05
ABS_MIN_COVERAGE = 0.25
DEFAULT_MIN_RELATIVE_BM25 = 0.15
# Cosines are on different scales: a random token reaches about 0.04 on hashed n-grams, and a
# one-word query reaches 0.9 on LSA, so the uncalibrated default depends on the vector method.
DEFAULT_MIN_COSINE: dict[VectorMethod, float] = {"ngram": 0.1, "lsa": 0.3}
# Larger than any cosine: the semantic path is switched off.
SEMANTIC_OFF = 1.01
_STEP = 1e-6


def default_floor(method: VectorMethod = "ngram") -> FloorParams:
    return FloorParams(
        min_relative_bm25=DEFAULT_MIN_RELATIVE_BM25,
        min_cosine=DEFAULT_MIN_COSINE[method],
        min_coverage=FLOOR_MIN_COVERAGE,
        calibrated=False,
    )


def effective_minimums(floor: FloorParams) -> tuple[float, float, float]:
    """(min_relative_bm25, min_cosine, min_coverage) after the hard lower bounds."""
    return (
        max(floor.min_relative_bm25, ABS_MIN_RELATIVE_BM25),
        max(floor.min_cosine, ABS_MIN_COSINE),
        max(floor.min_coverage, ABS_MIN_COVERAGE),
    )


def evidence_value(
    floor: FloorParams, relative_bm25: float, top_cosine: float, coverage: float
) -> float:
    """The scalar the floor judges, in multiples of the floor (see the module docstring)."""
    min_relative, min_cosine, min_coverage = effective_minimums(floor)
    lexical = min(max(relative_bm25, 0.0) / min_relative, max(coverage, 0.0) / min_coverage)
    semantic = (
        max(top_cosine, 0.0) / min_cosine if relative_bm25 >= floor.min_semantic_relative else 0.0
    )
    return round(max(lexical, semantic), 6)


def passes_floor(
    floor: FloorParams, relative_bm25: float, top_cosine: float, coverage: float
) -> bool:
    return evidence_value(floor, relative_bm25, top_cosine, coverage) >= FLOOR_THRESHOLD


def count_passing(floor: FloorParams, triples: Iterable[tuple[float, float, float]]) -> int:
    """How many (relative bm25, cosine, coverage) triples pass. Callers use it to report how many
    answerable dev questions are kept and how many unanswerable ones are rejected."""
    return sum(
        1 for bm25, cosine, coverage in triples if passes_floor(floor, bm25, cosine, coverage)
    )


def _round_down(value: float) -> float:
    return round(math.floor(value / _STEP + 1e-9) * _STEP, 6)


def _round_up(value: float) -> float:
    return round(math.ceil(value / _STEP - 1e-9) * _STEP, 6)


def calibrate_floor(
    answerable: list[tuple[float, float, float]],
    unanswerable: list[tuple[float, float, float]],
    method: VectorMethod = "ngram",
) -> FloorParams:
    """Inputs are (relative bm25, gated cosine, coverage) triples, taken from
    retrieval.ranking.judged_triples (the exact list search() judges, in the mode being shipped):
      answerable    one triple per dev question: that of its highest-ranked gold passage (a
                    question whose gold passage is not among the judged ones is a ranking miss,
                    not a floor question: leave it out);
      unanswerable  the triples of EVERY judged passage of every unanswerable dev question,
                    flattened, because search() answers if any one judged passage passes.

    Largest minimums that keep every answerable question, whichever path carries it:
      * an answerable question with coverage >= min_coverage and relative bm25 > 0 can pass
        lexically; every other one must pass on cosine. min_cosine = the smallest cosine among
        the latter.
      * min_relative_bm25 = the smallest relative bm25 among ALL the lexical questions, whether
        or not the cosine path would also keep them: the lexical path must stand on its own,
        because a cosine that happens to rescue a dev question says nothing about the next
        query (a one-word keyword has a low cosine and a high relative score).
      * if no answerable question needs the cosine path, it is opened only above every cosine an
        unanswerable question reached with coverage below min_coverage (off if there is none).
      * min_semantic_relative = the smallest relative bm25 among the cosine-only questions (0 if
        there is none): the cosine path needs at least that much lexical support.
    Values are rounded down (up in the last case) to 6 decimals so the boundary question still
    passes, then lifted to the hard lower bounds. A question the bounds exclude is not kept: use
    count_passing to see that. The unanswerable list never lowers a minimum. Empty
    `answerable` gives default_floor(method)."""
    if not answerable:
        return default_floor(method)
    min_coverage = FLOOR_MIN_COVERAGE
    lexical = [t for t in answerable if t[0] > 0.0 and t[2] >= min_coverage]
    cosine_only = [t for t in answerable if t not in lexical]

    min_semantic = 0.0
    if cosine_only:
        min_cosine = _round_down(min(t[1] for t in cosine_only))
        min_semantic = _round_down(min(t[0] for t in cosine_only))
    else:
        weak_coverage = [t[1] for t in unanswerable if t[2] < min_coverage]
        min_cosine = _round_up(max(weak_coverage)) + _STEP if weak_coverage else SEMANTIC_OFF
        min_cosine = min(min_cosine, SEMANTIC_OFF)
    min_relative = _round_down(min(t[0] for t in lexical)) if lexical else DEFAULT_MIN_RELATIVE_BM25
    return FloorParams(
        min_relative_bm25=max(min_relative, ABS_MIN_RELATIVE_BM25),
        min_cosine=max(min_cosine, ABS_MIN_COSINE),
        min_coverage=min_coverage,
        min_semantic_relative=min_semantic,
        calibrated=True,
    )
