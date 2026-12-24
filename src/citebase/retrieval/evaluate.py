"""Retrieval measurement and floor calibration shared by evals/run_retrieval.py,
scripts/build_index.py (--calibrate) and the tests (plan 3.5, 6.4, AC4, AC10).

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

Metrics, per question (plan 3.5), over the first 5 ranked chunks:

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
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from citebase.answer.normalize import reduce_text
from citebase.config import (
    FACTS_PATH,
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

TOP_K = 5  # recall and precision are measured on this many chunks
MRR_DEPTH = 10  # the API and the strip never go deeper
BOOTSTRAP_RESAMPLES = 1000
BOOTSTRAP_SEED = 20260105
KINDS_WITH_GOLD = ("single", "multi", "paraphrase", "superseded", "conflict", "restricted")
# Simplest first. Plan 3.5 orders BM25 only, then the n-gram vectors, then LSA; each hybrid sits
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
@dataclass(frozen=True)
class FloorCalibration:
    role: Role
    floor: FloorParams
    answerable_used: int  # dev questions with a gold fact in the floor-off top 5
    ranking_misses: int  # answerable dev questions with no gold fact in the floor-off top 5
    unanswerable_seen: int  # dev questions without gold facts that fed the calibration
    kept: int  # of the per-fact triples, how many pass the calibrated floor (all, by design)
    unanswerable_rejected: int  # of unanswerable_seen, how many the calibrated floor rejects


def _gold_triples(
    index: RoleIndex, role_eval: RoleEval, q: Question, mode: SearchMode
) -> list[tuple[float, float, float]]:
    """One triple per gold fact the floor-off top TOP_K holds: that of the highest-ranked passage
    that contains the fact. These are exactly the passages whose loss would lower recall@5 by
    fact, so the floor is calibrated to keep every one of them."""
    judged = judged_triples(index, q.question, mode=mode)[:TOP_K]
    out: list[tuple[float, float, float]] = []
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


def calibrate_role(
    index: RoleIndex, role_eval: RoleEval, dev_questions: Iterable[Question], mode: SearchMode
) -> FloorCalibration:
    """Per role floor from the dev questions of that role (plan 3.5). Uses retrieval.floor.
    calibrate_floor on the exact triples search() judges in the shipped mode, one per gold fact
    found in the floor-off top 5, so no fact that the ranking found is lost to the floor
    (recall@5 by fact with the floor on is at least the floor-off value on the dev split)."""
    from citebase.retrieval.floor import count_passing

    answerable: list[tuple[float, float, float]] = []
    unanswerable: list[tuple[float, float, float]] = []
    misses = 0
    used = 0
    n_unanswerable = 0
    per_question_unanswerable: list[list[tuple[float, float, float]]] = []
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
            n_unanswerable += 1
            triples = [t for _, t in judged_triples(index, q.question, mode=mode)]
            unanswerable.extend(triples)
            per_question_unanswerable.append(triples)
    floor = calibrate_floor(answerable, unanswerable, index.meta.vector_method)
    kept = count_passing(floor, answerable)
    rejected = sum(1 for ts in per_question_unanswerable if count_passing(floor, ts) == 0)
    return FloorCalibration(index.role, floor, used, misses, n_unanswerable, kept, rejected)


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
    """Plan 3.5 decision rule, exactly: among the methods whose overall dev recall@5 is no more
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


def group_by(items: Iterable[tuple[str, QuestionScore]]) -> dict[str, list[QuestionScore]]:
    out: dict[str, list[QuestionScore]] = defaultdict(list)
    for key, score in items:
        out[key].append(score)
    return dict(out)


Progress = Callable[[str], None]


def calibrate_index_dir(
    index_dir: Path,
    roles: Sequence[Role],
    questions: Sequence[Question] | None = None,
    facts: dict[str, Fact] | None = None,
) -> list[FloorCalibration]:
    """Calibrate the floor of already built role indexes on the dev questions and store it in each
    meta.json (nothing else in the folder changes). Runs in the shipped mode of each index
    (meta.default_mode) on the index's own chunks, so what is stored is what search() will judge.
    Raises if a gold fact is missing from the role's chunks."""
    questions = load_questions() if questions is None else questions
    facts = load_facts() if facts is None else facts
    dev = [q for q in questions if q.split == "dev"]
    out: list[FloorCalibration] = []
    for role in roles:
        index = read_role_index(role, index_dir)
        role_eval = RoleEval.build(role, list(index.docs.values()), index.chunks, dev, facts)
        if role_eval.unmatched_gold():
            raise ValueError(
                f"gold facts missing from the {role} index: {role_eval.unmatched_gold()}"
            )
        cal = calibrate_role(index, role_eval, dev, index.meta.default_mode)
        meta = index.meta.model_copy(update={"floor": cal.floor})
        (index_dir / role / "meta.json").write_text(
            dump_json(meta.model_dump(mode="json")), encoding="utf-8", newline="\n"
        )
        out.append(cal)
        del index, role_eval
        gc.collect()
    return out
