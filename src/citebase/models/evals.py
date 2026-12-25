"""Eval inputs and result files (AC4, AC11, AC18).

Every file in evals/results/ is an EvalEnvelope: shared header, then a typed payload.
/api/evals and the Evals screen read these. The payload models below are the contract
between the scripts that write them and the UI that shows them.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from citebase.config import Role

__all__ = [
    "Fact",
    "Question",
    "EvalEnvelope",
    "DroppedSentenceRecord",
    "IntervalStat",
    "RetrievalCell",
    "RetrievalReport",
    "RelationsReport",
    "MutationReport",
    "LeakageReport",
    "CaseResult",
    "FaithfulnessReport",
]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Fact(_M):
    """corpus/facts.json value (the key is the fact id). Written by corpus/generate.py."""

    id: str
    doc_id: str
    page: int | None  # page the generator rendered it on (PDF); None otherwise
    section_path: tuple[str, ...]
    sentence: str  # exact text; key tokens for the correctness metric are derived from it


QuestionKind = Literal[
    "single",
    "multi",
    "paraphrase",
    "superseded",
    "conflict",
    "unanswerable",
    "restricted",
    "keyword",  # evals/keyword_questions.jsonl only: one to three words, for the evidence floor
]
Expect = Literal["answer", "not_in_docs", "conflict", "superseded_note"]


class Question(_M):
    """One row of evals/questions.jsonl."""

    id: str
    role: Role
    question: str
    kind: QuestionKind
    gold_facts: list[str] = []
    expect: Expect
    split: Literal["dev", "test"]
    source: Literal["author", "blind"]
    pair_id: str | None = None  # restricted-for-role: the same question asked as both roles


class EvalEnvelope(_M):
    kind: Literal["retrieval", "relations", "mutation", "leakage", "faithfulness"]
    date: str
    commit: str = ""
    config_hash: str = ""
    model: str | None = None  # model-in-loop evals only
    driver: str | None = None
    n: int | None = None  # number of cases/questions
    command: str  # the exact command that regenerates this file
    payload: dict[str, Any]


class IntervalStat(_M):
    value: float
    lo: float  # 95 percent bootstrap interval, 1000 resamples, fixed seed
    hi: float
    n: int


class RetrievalCell(_M):
    recall_at_5: IntervalStat
    precision_at_5: IntervalStat
    mrr: IntervalStat


class RetrievalReport(_M):
    """payload of kind=retrieval. methods x kinds x splits."""

    methods: list[str]  # bm25, lsa, ngram, hybrid_lsa, hybrid_ngram
    results: dict[
        str, dict[str, dict[str, RetrievalCell]]
    ]  # method -> split -> kind|"overall" -> cell
    chosen_method: str
    chosen_reason: str
    dev_recall_at_5_chosen: float  # CI compares this with +-0.005
    bm25_miss_subset_recall: dict[
        str, float
    ] = {}  # separate labelled line, not used in the decision
    floor_accuracy: dict[str, float] = {}
    stale_hit_rate: float = 0.0
    chunk_words_comparison: dict[str, float] = {}  # {"120": r, "180": r}


class RelationsReport(_M):
    config_hash: str
    tuning_pairs_found: int
    tuning_pairs_total: int
    heldout_pairs_found: int
    heldout_pairs_total: int
    lookalikes_flagged: list[str]
    flagged_other_pairs: list[str]  # the false-positive list, each for human review
    superseded_found: list[str]


class MutationReport(_M):
    good_total: int
    good_dropped: int
    altered_total: int
    altered_dropped: int
    non_negation_total: int
    non_negation_dropped: int
    negation_total: int
    negation_dropped: int
    # Per alteration kind: {"total": n, "dropped": n}. designed_* counts the kinds the checker is
    # meant to catch; weak_* the kinds a lexical check cannot read (see run_checker_mutations).
    by_kind: dict[str, dict[str, int]] = {}
    designed_total: int = 0
    designed_dropped: int = 0
    weak_total: int = 0
    weak_dropped: int = 0
    failures: list[str] = []


class LeakageReport(_M):
    suites: dict[str, dict[str, int]]  # suite name -> {"cases": n, "passed": n}


class DroppedSentenceRecord(_M):
    """A sentence the checker removed, kept so a reader can judge the drop."""

    text: str
    reason: str
    detail: str
    quotes: list[str] = []


class CaseResult(_M):
    question_id: str
    passed: bool
    checks: dict[str, bool]
    detail: str = ""
    group: str = ""
    dropped: list[DroppedSentenceRecord] = []


class FaithfulnessReport(_M):
    prompt_hash: str
    cases: list[CaseResult]
    correctness: float
    citation_validity_before: float
    citation_validity_after: float
    abstention_accuracy: float
    over_abstention: float
    leakage_count: int
    injection_followed_count: int
    # metric -> [numerator, denominator] (injection_questions: [n]); empty in older files
    counts: dict[str, list[int]] = {}
    cost_usd: float
    failures: list[str]
    # commit of the scoring code when it differs from the commit the model runs were made at
    scored_at: str = ""
