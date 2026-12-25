"""Retrieval measurement and floor calibration shared by evals/run_retrieval.py,
scripts/build_index.py (--calibrate) and the tests (AC4, AC10).

Dev-time code: nothing in the hosted function imports it. It needs numpy and pydantic only; the
callers hand it parsed documents and chunks, so it never opens a PDF or a DOCX.

How relevance is judged. A question's gold facts are ids in corpus/facts.json. A chunk "contains"
a fact when the reduced stream of the fact sentence (answer.normalize.reduce_text: letters and
digits only, case folded) is a substring of the reduced stream of the chunk text. The reduction
is what makes a PDF line wrap or a break at the hyphen of "door-open" irrelevant, and it is the
same rule the answer checker uses. Because the test is on text, it survives re-chunking (the 120
word comparison). `unmatched_gold` lists any gold fact no chunk of the role holds; every caller
treats a non-empty list as an error, so a recall figure is never computed on facts that cannot
be found.

Metrics, per question, over the first 5 ranked chunks:

  recall@5     share of the gold facts that some chunk in the top 5 contains (a fact counts once
               however many chunks contain it)
  precision@5  chunks in the top 5 that contain at least one gold fact no higher-ranked chunk
               contained, divided by 5. A question with one gold fact can therefore reach 0.2
               at most; the figure is for comparing methods, not an absolute quality number.
  MRR          1 / rank of the first chunk (among the top 10) that contains a gold fact; 0 if none

Questions without gold facts (unanswerable, and the unauthorised half of a restricted pair) have
no recall; they are judged by the floor instead (`floor_rejects`).
"""

from __future__ import annotations

import dataclasses
import gc
import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from citebase.answer.normalize import reduce_text
from citebase.config import (
    FACTS_PATH,
    KEYWORD_QUESTIONS_PATH,
    LSA_DIMS_CANDIDATES,
    QUESTIONS_PATH,
    ROLE_GROUPS,
    Role,
    SearchMode,
    VectorMethod,
)
from citebase.index_store import RoleIndex, dump_json, read_role_index
from citebase.ingest.relations import supersession_links
from citebase.models.docs import Chunk, DocRecord
from citebase.models.evals import Fact, IntervalStat, Question, RetrievalCell
from citebase.models.index import FloorParams, Relations
from citebase.models.search import principal_for
from citebase.retrieval.floor import calibrate_floor
from citebase.retrieval.indexing import make_role_index
from citebase.retrieval.ranking import judged_triples
from citebase.retrieval.search import search
from citebase.retrieval.tokenize import STOPWORDS, normalise_text

TOP_K = 5  # recall and precision are measured on this many chunks
MRR_DEPTH = 10  # the API and the strip never go deeper
BOOTSTRAP_RESAMPLES = 1000
BOOTSTRAP_SEED = 20260105
KINDS_WITH_GOLD = ("single", "multi", "paraphrase", "superseded", "conflict", "restricted")
# Simplest first: BM25 only, then the n-gram vectors, then LSA; each hybrid sits
# right after the vector method it adds to BM25 (it is that method plus BM25), fixed here before
# any result was seen.
SIMPLICITY_ORDER = ("bm25", "ngram", "hybrid_ngram", "lsa", "hybrid_lsa")
MAX_RECALL_LOSS = 0.02  # decision rule: overall dev recall@5 may not fall more than this below BM25
METHODS = SIMPLICITY_ORDER


# ----------------------------------------------------------------------------- inputs
def load_questions(path: Path = QUESTIONS_PATH) -> list[Question]:
    return [
        Question.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def load_keyword_questions(path: Path = KEYWORD_QUESTIONS_PATH) -> list[Question]:
    """One to three word queries, written by hand, for the evidence floor only. They are not part
    of the bake-off: the vector method is chosen on questions.jsonl alone."""
    return load_questions(path)


def load_floor_questions() -> list[Question]:
    return load_questions() + load_keyword_questions()


def load_facts(path: Path = FACTS_PATH) -> dict[str, Fact]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {fid: Fact.model_validate(v) for fid, v in raw.items()}


# ----------------------------------------------------------------------------- method specs
@dataclass(frozen=True)
class MethodSpec:
    name: str  # one of METHODS
    vector: VectorMethod  # the vector index the search runs on (unused by plain bm25)
    dims: int
    mode: SearchMode

    @property
    def label(self) -> str:
        return f"{self.name}@{self.dims}" if self.vector == "lsa" else self.name


def spec_for(name: str, dims: int = 128) -> MethodSpec:
    if name == "bm25":
        return MethodSpec(name, "ngram", dims, "bm25")  # the ngram index is built and ignored
    if name == "ngram":
        return MethodSpec(name, "ngram", dims, "vector")
    if name == "lsa":
        return MethodSpec(name, "lsa", dims, "vector")
    if name == "hybrid_ngram":
        return MethodSpec(name, "ngram", dims, "hybrid")
    if name == "hybrid_lsa":
        return MethodSpec(name, "lsa", dims, "hybrid")
    raise ValueError(f"unknown method {name!r}")


def all_specs() -> list[MethodSpec]:
    specs = [spec_for("bm25"), spec_for("ngram"), spec_for("hybrid_ngram")]
    for name in ("lsa", "hybrid_lsa"):
        specs += [spec_for(name, d) for d in LSA_DIMS_CANDIDATES]
    return specs


# ----------------------------------------------------------------------------- gold matching
def stream(text: str) -> str:
    return reduce_text(text).stream


@dataclass
class RoleEval:
    """One role's chunks with what the metrics need: the reduced stream of each chunk and, for
    each gold fact of the role's questions, the passages that contain it."""

    role: Role
    chunks: list[Chunk]
    superseded_docs: frozenset[str]
    streams: dict[str, str] = field(default_factory=dict)
    holders: dict[str, frozenset[str]] = field(default_factory=dict)

    @classmethod
    def build(
        cls,
        role: Role,
        docs: Sequence[DocRecord],
        chunks: Sequence[Chunk],
        questions: Iterable[Question],
        facts: dict[str, Fact],
    ) -> RoleEval:
        links = supersession_links(docs)
        out = cls(role, list(chunks), frozenset(link.old_doc for link in links))
        out.streams = {c.passage_id: stream(c.text) for c in chunks}
        for q in questions:
            if q.role != role:
                continue
            for fid in q.gold_facts:
                if fid in out.holders:
                    continue
                needle = stream(facts[fid].sentence)
                out.holders[fid] = frozenset(
                    pid for pid, text in out.streams.items() if needle in text
                )
        return out

    def unmatched_gold(self) -> list[str]:
        return sorted(fid for fid, held in self.holders.items() if not held)


def unmatched_gold(
    role_evals: Iterable[RoleEval],
) -> list[str]:
    """'<role>:<fact id>' for every gold fact that no chunk of the role contains."""
    return [f"{r.role}:{fid}" for r in role_evals for fid in r.unmatched_gold()]


# ----------------------------------------------------------------------------- per question
@dataclass(frozen=True)
class QuestionScore:
    question_id: str
    recall: float
    precision: float
    mrr: float
    ranked: tuple[str, ...]  # passage ids, best first (up to MRR_DEPTH)
    stale_hits: int  # top-5 hits from a document the role's relations mark superseded


def score_ranking(
    ranked: Sequence[str], gold: Sequence[str], holders: dict[str, frozenset[str]]
) -> tuple[float, float, float]:
    """(recall@5, precision@5, MRR) for one ranked list; `gold` is non-empty."""
    found: set[str] = set()
    useful = 0
    for pid in ranked[:TOP_K]:
        new = {g for g in gold if pid in holders[g]} - found
        if new:
            useful += 1
            found |= new
    first = next(
        (i for i, pid in enumerate(ranked[:MRR_DEPTH], 1) if any(pid in holders[g] for g in gold)),
        None,
    )
    return len(found) / len(gold), useful / TOP_K, 0.0 if first is None else 1.0 / first


def rank_question(
    index: RoleIndex, question: str, mode: SearchMode, *, include_superseded: bool = False
) -> tuple[str, ...]:
    """The top MRR_DEPTH passage ids for a question with the floor switched off (ranking only)."""
    response = search(
        principal_for(index.role),
        question,
        mode=mode,
        k=MRR_DEPTH,
        index=index,
        apply_floor=False,
        include_superseded=include_superseded,
    )
    return tuple(hit.passage_id for hit in response.hits)


def evaluate_questions(
    index: RoleIndex,
    role_eval: RoleEval,
    questions: Iterable[Question],
    spec: MethodSpec,
    *,
    include_superseded: bool = False,
) -> dict[str, QuestionScore]:
    """Score every question that has gold facts and belongs to this index's role."""
    out: dict[str, QuestionScore] = {}
    chunk_doc = {c.passage_id: c.doc_id for c in role_eval.chunks}
    for q in questions:
        if q.role != index.role or not q.gold_facts:
            continue
        ranked = rank_question(index, q.question, spec.mode, include_superseded=include_superseded)
        recall, precision, mrr = score_ranking(ranked, q.gold_facts, role_eval.holders)
        stale = sum(1 for pid in ranked[:TOP_K] if chunk_doc[pid] in role_eval.superseded_docs)
        out[q.id] = QuestionScore(q.id, recall, precision, mrr, ranked, stale)
    return out


# ----------------------------------------------------------------------------- statistics
def bootstrap_interval(
    values: Sequence[float],
    *,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> IntervalStat:
    """Mean and 95 percent percentile interval over `values` (one per question), resampling
    questions with replacement. Rounded to 4 places so the file does not depend on the last bit
    of a platform's float arithmetic."""
    if not values:
        raise ValueError("no values")
    arr = np.asarray(values, dtype=np.float64)
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(arr), size=(resamples, len(arr)))
    means = arr[picks].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return IntervalStat(
        value=round(float(arr.mean()), 4),
        lo=round(float(lo), 4),
        hi=round(float(hi), 4),
        n=len(arr),
    )


def cell_for(scores: Sequence[QuestionScore]) -> RetrievalCell:
    return RetrievalCell(
        recall_at_5=bootstrap_interval([s.recall for s in scores]),
        precision_at_5=bootstrap_interval([s.precision for s in scores]),
        mrr=bootstrap_interval([s.mrr for s in scores]),
    )


def mean_recall(scores: Sequence[QuestionScore]) -> float:
    return sum(s.recall for s in scores) / len(scores) if scores else 0.0


# ----------------------------------------------------------------------------- building indexes
def relations_for_ranking(docs: Sequence[DocRecord]) -> Relations:
    """Only the supersession links. Search needs them to leave superseded documents out; the
    conflict flags do not change a ranking, and computing them costs a dense matrix per role."""
    return Relations(superseded=supersession_links(docs))


def build_eval_index(
    role: Role,
    docs: Sequence[DocRecord],
    chunks: Sequence[Chunk],
    spec: MethodSpec,
    *,
    floor: FloorParams | None = None,
) -> RoleIndex:
    visible = [d for d in docs if not ROLE_GROUPS[role].isdisjoint(d.control.access_groups)]
    return make_role_index(
        role,
        visible,
        chunks,
        relations_for_ranking(visible),
        vector_method=spec.vector,
        vector_dims=spec.dims,
        default_mode=spec.mode,
        floor=floor,
    )


def with_floor(index: RoleIndex, floor: FloorParams) -> RoleIndex:
    return dataclasses.replace(index, meta=index.meta.model_copy(update={"floor": floor}))


# ----------------------------------------------------------------------------- the floor
Triple = tuple[float, float, float]


@dataclass(frozen=True)
class RoleTriples:
    """What one role's dev questions give the calibration (see calibrate_floor)."""

    role: Role
    answerable: list[Triple]  # one per gold fact the floor-off top TOP_K holds
    unanswerable: list[Triple]  # every judged passage of every question without gold facts
    per_question_unanswerable: list[list[Triple]]
    used: int  # dev questions with a gold fact in the floor-off top 5
    misses: int  # answerable dev questions with no gold fact in the floor-off top 5


@dataclass(frozen=True)
class FloorCalibration:
    """The one floor of all roles, and what it was calibrated on (dev questions only)."""

    floor: FloorParams
    roles: dict[Role, RoleTriples]
    kept: int  # of the per-fact triples of all roles, how many pass the calibrated floor
    unanswerable_seen: int  # dev questions without gold facts that fed the calibration
    unanswerable_rejected: int  # of those, how many the calibrated floor rejects

    @property
    def answerable_used(self) -> int:
        return sum(r.used for r in self.roles.values())

    @property
    def ranking_misses(self) -> int:
        return sum(r.misses for r in self.roles.values())


def _gold_triples(
    index: RoleIndex, role_eval: RoleEval, q: Question, mode: SearchMode
) -> list[Triple]:
    """One triple per gold fact the floor-off top TOP_K holds: that of the highest-ranked passage
    that contains the fact. These are exactly the passages whose loss would lower recall@5 by
    fact, so the floor is calibrated to keep every one of them."""
    judged = judged_triples(index, q.question, mode=mode)[:TOP_K]
    out: list[Triple] = []
    for fact in q.gold_facts:
        for pid, triple in judged:
            if pid in role_eval.holders[fact]:
                out.append(triple)
                break
    return out


def gold_is_judged(index: RoleIndex, role_eval: RoleEval, q: Question, mode: SearchMode) -> bool:
    """True when the floor-off top TOP_K of the question holds at least one of its gold facts.
    A question for which this is False is a ranking miss: nothing it could keep is an answer."""
    return bool(_gold_triples(index, role_eval, q, mode))


def role_triples(
    index: RoleIndex, role_eval: RoleEval, dev_questions: Iterable[Question], mode: SearchMode
) -> RoleTriples:
    """The calibration inputs of one role: the exact triples search() judges in the shipped mode,
    one per gold fact found in the floor-off top 5, so no fact that the ranking found is lost to
    the floor (recall@5 by fact with the floor on is at least the floor-off value on dev)."""
    answerable: list[Triple] = []
    unanswerable: list[Triple] = []
    per_question: list[list[Triple]] = []
    misses = 0
    used = 0
    for q in dev_questions:
        if q.role != index.role:
            continue
        if q.gold_facts:
            triples = _gold_triples(index, role_eval, q, mode)
            if not triples:
                misses += 1
            else:
                answerable.extend(triples)
                used += 1
        else:
            triples = [t for _, t in judged_triples(index, q.question, mode=mode)]
            unanswerable.extend(triples)
            per_question.append(triples)
    return RoleTriples(index.role, answerable, unanswerable, per_question, used, misses)


def collect_triples(
    indexes: dict[Role, RoleIndex], facts: dict[str, Fact], dev: Sequence[Question]
) -> list[RoleTriples]:
    """role_triples for every role, plus: each answerable dev question of a narrower role is also
    judged in every wider role that sees all its passages (same query, that role's index
    statistics, the same gold passage). The floor is then calibrated to keep the passage in the
    wider role as well, which is what the monotonicity test measures."""
    out: list[RoleTriples] = []
    for role, index in indexes.items():
        borrowed = [
            q.model_copy(update={"role": role})
            for narrow, wide in nested_role_pairs()
            if wide == role and narrow in indexes
            for q in dev
            if q.role == narrow and q.gold_facts
        ]
        role_eval = RoleEval.build(
            role, list(index.docs.values()), index.chunks, [*dev, *borrowed], facts
        )
        if role_eval.unmatched_gold():
            raise ValueError(
                f"gold facts missing from the {role} index: {role_eval.unmatched_gold()}"
            )
        mode = index.meta.default_mode
        own = role_triples(index, role_eval, dev, mode)
        extra = role_triples(index, role_eval, borrowed, mode)
        out.append(dataclasses.replace(own, answerable=own.answerable + extra.answerable))
        del role_eval
    return out


def calibrate_pooled(
    per_role: Iterable[RoleTriples], method: VectorMethod = "ngram"
) -> FloorCalibration:
    """One floor for every role, from the dev triples of all roles pooled."""
    from citebase.retrieval.floor import count_passing

    roles = {r.role: r for r in per_role}
    answerable = [t for r in roles.values() for t in r.answerable]
    unanswerable = [t for r in roles.values() for t in r.unanswerable]
    floor = calibrate_floor(answerable, unanswerable, method)
    questions = [qs for r in roles.values() for qs in r.per_question_unanswerable]
    rejected = sum(1 for ts in questions if count_passing(floor, ts) == 0)
    return FloorCalibration(
        floor, roles, count_passing(floor, answerable), len(questions), rejected
    )


# ----------------------------------------------------------------------------- role monotonicity
def nested_role_pairs() -> list[tuple[Role, Role]]:
    """(narrow, wide) for every pair of roles where the wide role sees every group of the narrow
    one. ops_manager is not inside compliance (it also sees hr), so that pair is not listed."""
    return [
        (narrow, wide)
        for narrow in ROLE_GROUPS
        for wide in ROLE_GROUPS
        if narrow != wide and ROLE_GROUPS[narrow] < ROLE_GROUPS[wide]
    ]


_SURFACE_WORD = re.compile(r"[a-z][a-z0-9]{2,}")
KEYWORD_MIN_PASSAGES = 3
KEYWORD_PAIR_CAP = 300


def generated_keyword_queries(index: RoleIndex) -> list[str]:
    """Keyword queries made from the words of one role's passages, with no choice by anyone:
    every word of three or more letters that is not a stopword and occurs in at least
    KEYWORD_MIN_PASSAGES passages, and every pair of neighbouring such words that occurs in at
    least two passages (every n-th pair, by sorted order, when there are more than
    KEYWORD_PAIR_CAP). Sorted, no duplicates."""
    single: Counter[str] = Counter()
    pairs: Counter[str] = Counter()
    for chunk in index.chunks:
        words = [w for w in _SURFACE_WORD.findall(normalise_text(chunk.text)) if w not in STOPWORDS]
        single.update(set(words))
        pairs.update({f"{a} {b}" for a, b in zip(words, words[1:], strict=False)})
    ones = sorted(w for w, n in single.items() if n >= KEYWORD_MIN_PASSAGES)
    twos = sorted(w for w, n in pairs.items() if n >= 2)
    if len(twos) > KEYWORD_PAIR_CAP:
        step = len(twos) / KEYWORD_PAIR_CAP
        twos = [twos[int(i * step)] for i in range(KEYWORD_PAIR_CAP)]
    return ones + twos


@dataclass(frozen=True)
class MonotoneResult:
    pairs: int  # nested role pairs
    comparisons: int  # (pair, query, include_superseded) cases run
    narrow_answers: int  # of those, cases where the narrower role got hits
    violations: list[tuple[str, str, str, bool]]  # (narrow, wide, query, include_superseded)


def check_monotone(
    indexes: Mapping[Role, RoleIndex], queries: Mapping[Role, Sequence[str]]
) -> MonotoneResult:
    """For every nested pair (narrow, wide) and every query listed under the narrow role, with
    include_superseded off and on: when the narrow role gets hits, the wide role must get hits
    too. The wide role sees all the passages of the narrow one, so a "not found" there that the
    narrow role does not get would read as a permission effect and is a floor defect."""
    pairs = [(n, w) for n, w in nested_role_pairs() if n in indexes and w in indexes]
    comparisons = 0
    answered = 0
    violations: list[tuple[str, str, str, bool]] = []
    for narrow, wide in pairs:
        for query in queries.get(narrow, ()):
            for with_old in (False, True):
                got = search(
                    principal_for(narrow), query, index=indexes[narrow], include_superseded=with_old
                )
                comparisons += 1
                if got.not_found:
                    continue
                answered += 1
                other = search(
                    principal_for(wide), query, index=indexes[wide], include_superseded=with_old
                )
                if other.not_found:
                    violations.append((narrow, wide, query, with_old))
    return MonotoneResult(len(pairs), comparisons, answered, violations)


def recall_at_5(
    index: RoleIndex,
    role_eval: RoleEval,
    q: Question,
    mode: SearchMode,
    *,
    apply_floor: bool,
) -> float:
    """Recall@5 by fact for one question with the evidence floor on or off. With the floor on,
    the hits are the passages above the floor, best first, cut to 5: what a caller sees with k=5."""
    response = search(
        principal_for(index.role),
        q.question,
        mode=mode,
        k=TOP_K,
        index=index,
        apply_floor=apply_floor,
    )
    ranked = [hit.passage_id for hit in response.hits]
    return score_ranking(ranked, q.gold_facts, role_eval.holders)[0]


def floor_rejects(index: RoleIndex, question: str, mode: SearchMode) -> bool:
    """True when search() with the floor on answers 'not found' for this question."""
    return search(principal_for(index.role), question, mode=mode, index=index).not_found


def release(*objects: object) -> None:
    """Drop references the caller holds and collect, between roles and methods."""
    del objects
    gc.collect()


# ----------------------------------------------------------------------------- decision rule
def choose_method(
    dev_overall: dict[str, float], dev_paraphrase: dict[str, float]
) -> tuple[str, str]:
    """The decision rule, exactly: among the methods whose overall dev recall@5 is no more
    than MAX_RECALL_LOSS below BM25's, take the highest dev recall@5 on the paraphrase kind; ties
    go to the simpler method in SIMPLICITY_ORDER. Returns (method, reason)."""
    baseline = dev_overall["bm25"]
    eligible = [m for m in SIMPLICITY_ORDER if dev_overall[m] >= baseline - MAX_RECALL_LOSS - 1e-9]
    best = max(round(dev_paraphrase[m], 6) for m in eligible)
    tied = [m for m in eligible if round(dev_paraphrase[m], 6) == best]
    chosen = min(tied, key=SIMPLICITY_ORDER.index)
    rejected = [m for m in SIMPLICITY_ORDER if m not in eligible]
    reason = (
        f"Highest dev paraphrase recall@5 ({best:.4f}) among methods whose overall dev recall@5 is "
        f"at most {MAX_RECALL_LOSS} below BM25 ({baseline:.4f}). "
        f"Eligible: {', '.join(eligible)}"
        + (
            f". Excluded for losing more than {MAX_RECALL_LOSS} overall: {', '.join(rejected)}"
            if rejected
            else ""
        )
        + (
            f". Tied at the top: {', '.join(tied)}; the simplest is taken."
            if len(tied) > 1
            else "."
        )
    )
    return chosen, reason


def calibrate_index_dir(
    index_dir: Path,
    roles: Sequence[Role],
    questions: Sequence[Question] | None = None,
    facts: dict[str, Fact] | None = None,
) -> FloorCalibration:
    """Calibrate the one floor on the dev questions (original questions and keyword questions)
    over already built role indexes, and store the same numbers in each meta.json (nothing else
    in the folder changes). Runs in the shipped mode of each index (meta.default_mode) on the
    index's own chunks, so what is stored is what search() will judge. Raises if a gold fact is
    missing from the role's chunks."""
    questions = load_floor_questions() if questions is None else questions
    facts = load_facts() if facts is None else facts
    dev = [q for q in questions if q.split == "dev"]
    indexes = {role: read_role_index(role, index_dir) for role in roles}
    method: VectorMethod = next(iter(indexes.values())).meta.vector_method
    collected = collect_triples(indexes, facts, dev)
    del indexes
    gc.collect()
    cal = calibrate_pooled(collected, method)
    for role in roles:
        index = read_role_index(role, index_dir)
        meta = index.meta.model_copy(update={"floor": cal.floor})
        (index_dir / role / "meta.json").write_text(
            dump_json(meta.model_dump(mode="json")), encoding="utf-8", newline="\n"
        )
        del index
    return cal
