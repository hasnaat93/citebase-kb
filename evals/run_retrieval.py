"""Retrieval bake-off, decision rule, floor calibration report (AC4, AC10).

    python evals/run_retrieval.py                 # full run: writes the result file, the notes
                                                  # and the three tuned lines of config.py
    python evals/run_retrieval.py --fast          # dev recall@5 of the shipped index only,
                                                  # compared with the committed number (CI)

What the full run does, in order (nothing here looks at the test split to decide anything):

1. Parse corpus/out once, chunk it, and check that every gold fact of every question is contained
   in at least one chunk of the asking role (otherwise stop: a recall figure on facts that cannot
   be found would be meaningless).
2. For each of bm25, ngram, lsa (64, 128, 256 dimensions), hybrid_ngram and hybrid_lsa (RRF, k=60),
   build each role's index in memory and rank every question that has gold facts, floor off.
   Recall@5 (by fact), precision@5 and MRR, per kind and overall, dev and test, with n and a 95
   percent bootstrap interval (1,000 resamples over questions, fixed seed).
3. Pick the LSA dimensions of each LSA method on dev (highest dev paraphrase recall@5, ties go to
   fewer dimensions), then apply the decision rule on dev: among methods whose overall
   dev recall@5 is at most 0.02 below BM25's, the highest dev paraphrase recall@5; ties go to the
   simpler method, in the order bm25, ngram, hybrid_ngram, lsa, hybrid_lsa.
4. Write VECTOR_METHOD, LSA_DIMS and DEFAULT_MODE of the choice to config.py.
5. Calibrate ONE evidence floor, the same for every role, on the dev questions of all roles
   together (retrieval.floor.calibrate_floor; the questions of evals/questions.jsonl and the
   keyword questions of evals/keyword_questions.jsonl) and report, for dev and test separately,
   which unanswerable and restricted-for-role questions the floor rejects and which it lets
   through, and which answerable questions it keeps. Also count the cases where a role that
   sees every passage of a narrower role gets "not found" and the narrower one does not, and
   how many generated one-word and two-word queries get "not found". The test split is only
   measured. The keyword questions are not part of the bake-off.
6. Chunk size 120 against 180 for the chosen method (dev overall recall@5), the stale-hit rate
   (hits from superseded documents in the default ranking; must be 0), and, as a separate
   labelled line that the decision does not use, the recall of every method on the paraphrase
   questions that BM25 misses.
7. Write evals/results/retrieval-<date>.json (an EvalEnvelope, payload RetrievalReport) and
   docs/vector-choice.md.

The committed role indexes are built afterwards with `python scripts/build_index.py --calibrate`,
which repeats step 5 on the committed chunks and stores the same floor in every role's meta.json.

Result-file conventions inside the typed payload (it validates as models.evals.RetrievalReport):
  results[method][split][kind or "overall"]     the per-cell numbers; "lsa" and "hybrid_lsa" hold the
                                                dimensions chosen on dev; "lsa@64" ... hold every
                                                dimension tried
  chosen_method                                  "bm25", "ngram", "hybrid_ngram", "lsa@128", ...
  floor_accuracy["case.<question id>"]           1.0 when the shipped floor behaves as expected on
                                                that question (rejects an unanswerable or
                                                unauthorised one, keeps an answerable one)
  floor_accuracy["floor.<name>"]                 the calibrated minimums (the same for all roles) and
                                                the counts behind them; "floor.<role>.<name>" holds
                                                the per role counts
  floor_accuracy["monotone.<questions|generated>.<name>"]
                                                the role-nesting check (pairs, cases, narrower role
                                                answers, violations)
  floor_accuracy["generated.<role>.<single|pair>_<n|not_found>"]
                                                generated keyword queries and how many are refused
  bm25_miss_subset_recall                        recall@5 of each method on those questions;
                                                "n_questions" is how many there are (not a method)
"""

from __future__ import annotations

import argparse
import datetime
import gc
import json
import re
import subprocess
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from citebase import config  # noqa: E402
from citebase.config import ROLES, Role  # noqa: E402
from citebase.index_store import RoleIndex, read_role_index  # noqa: E402
from citebase.ingest.build import corpus_files  # noqa: E402
from citebase.ingest.chunker import chunk_document  # noqa: E402
from citebase.ingest.parsers import ParsedDoc, parse_file  # noqa: E402
from citebase.models.docs import Chunk, DocRecord  # noqa: E402
from citebase.models.evals import EvalEnvelope, Fact, Question, RetrievalCell, RetrievalReport  # noqa: E402
from citebase.retrieval import evaluate as ev  # noqa: E402
from citebase.retrieval.floor import default_floor  # noqa: E402

RESULTS_DIR = config.RESULTS_DIR
DOC_PATH = ROOT / "docs" / "vector-choice.md"
CONFIG_PATH = ROOT / "src" / "citebase" / "config.py"
COMMAND = "python evals/run_retrieval.py"
RESULT_GLOB = "retrieval-2*.json"
FAST_TOLERANCE = 0.005

KIND_LABEL = {
    "single": "single document",
    "multi": "multi document",
    "paraphrase": "paraphrase",
    "superseded": "superseded",
    "conflict": "conflict",
    "restricted": "restricted (authorised role)",
    "keyword": "keyword queries (1 to 3 words)",
}


# --------------------------------------------------------------------------------- inputs
load_questions = ev.load_questions
load_facts = ev.load_facts


def parse_corpus(corpus_dir: Path) -> list[ParsedDoc]:
    return [parse_file(p) for p in corpus_files(corpus_dir)]


def chunk_corpus(parsed: Sequence[ParsedDoc], words: int) -> tuple[list[DocRecord], list[Chunk]]:
    docs: list[DocRecord] = []
    chunks: list[Chunk] = []
    for item in parsed:
        record, pieces = chunk_document(item, words)
        docs.append(record)
        chunks.extend(pieces)
    return docs, chunks


def role_evals_for(
    docs: Sequence[DocRecord],
    chunks: Sequence[Chunk],
    questions: Sequence[Question],
    facts: dict[str, Fact],
) -> dict[Role, ev.RoleEval]:
    from citebase.ingest.build import visible_documents

    out: dict[Role, ev.RoleEval] = {}
    for role in ROLES:
        vis_docs, vis_chunks = visible_documents(role, docs, chunks)
        out[role] = ev.RoleEval.build(role, vis_docs, vis_chunks, questions, facts)
    missing = ev.unmatched_gold(out.values())
    if missing:
        raise SystemExit(f"gold facts that no chunk of the asking role contains: {missing}")
    return out


# --------------------------------------------------------------------------------- scoring
Scores = dict[str, dict[str, ev.QuestionScore]]  # spec label -> question id -> score


def score_all(
    docs: Sequence[DocRecord],
    chunks: Sequence[Chunk],
    questions: Sequence[Question],
    role_evals: dict[Role, ev.RoleEval],
    specs: Sequence[ev.MethodSpec],
    log: Any = print,
) -> Scores:
    scores: Scores = {s.label: {} for s in specs}
    groups: dict[tuple[str, int], list[ev.MethodSpec]] = defaultdict(list)
    for s in specs:
        groups[(s.vector, s.dims)].append(s)
    for members in groups.values():
        for role in ROLES:
            index = ev.build_eval_index(role, docs, chunks, members[0])
            for spec in members:
                got = ev.evaluate_questions(index, role_evals[role], questions, spec)
                scores[spec.label].update(got)
            del index
            gc.collect()
        log(f"  scored {', '.join(m.label for m in members)}")
    return scores


def aggregate(
    scores: Scores, questions: Sequence[Question], labels: Sequence[str]
) -> dict[str, dict[str, dict[str, RetrievalCell]]]:
    by_id = {q.id: q for q in questions}
    out: dict[str, dict[str, dict[str, RetrievalCell]]] = {}
    for label in labels:
        per_split: dict[str, dict[str, RetrievalCell]] = {}
        for split in ("dev", "test"):
            cells: dict[str, RetrievalCell] = {}
            rows = [
                (by_id[qid], s) for qid, s in scores[label].items() if by_id[qid].split == split
            ]
            for kind in ev.KINDS_WITH_GOLD:
                picked = [s for q, s in rows if q.kind == kind]
                if picked:
                    cells[kind] = ev.cell_for(picked)
            if rows:
                cells["overall"] = ev.cell_for([s for _, s in rows])
            per_split[split] = cells
        out[label] = per_split
    return out


def split_recall(
    scores: dict[str, ev.QuestionScore], by_id: dict[str, Question], split: str, kind: str | None
) -> float:
    picked = [
        s
        for qid, s in scores.items()
        if by_id[qid].split == split and kind in (None, by_id[qid].kind)
    ]
    return ev.mean_recall(picked)


# --------------------------------------------------------------------------------- floor
def is_keyword(q: Question) -> bool:
    return q.id.startswith("q-kw-")


def floor_report(
    docs: Sequence[DocRecord],
    chunks: Sequence[Chunk],
    questions: Sequence[Question],
    role_evals: dict[Role, ev.RoleEval],
    spec: ev.MethodSpec,
) -> tuple[dict[str, float], ev.FloorCalibration]:
    """Calibrate ONE floor on the dev questions of all roles (the original questions and the
    keyword questions), then measure it on dev and test (and, for comparison, the uncalibrated
    default one). The test split is only measured. `questions` holds both files."""
    out: dict[str, float] = {}
    tallies: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # name -> [good, n]
    recalls: dict[str, list[float]] = defaultdict(list)  # "<on|off>.<split>.<kind>" -> per question

    def note(name: str, good: bool) -> None:
        tallies[name][1] += 1
        tallies[name][0] += int(good)

    dev = [q for q in questions if q.split == "dev"]
    indexes = {role: ev.build_eval_index(role, docs, chunks, spec) for role in ROLES}
    cal = ev.calibrate_pooled(ev.collect_triples(indexes, load_facts(), dev), spec.vector)
    shipped = {role: ev.with_floor(index, cal.floor) for role, index in indexes.items()}
    uncalibrated = {
        role: ev.with_floor(index, default_floor(spec.vector)) for role, index in indexes.items()
    }
    for q in questions:
        role = q.role
        kw = is_keyword(q)
        kind = (
            "answerable"
            if q.gold_facts
            else ("restricted_unauthorised" if q.kind == "restricted" else "unanswerable")
        )
        if kw:
            kind = f"keyword_{kind}"
        for tag, idx in (("", shipped[role]), ("default_floor.", uncalibrated[role])):
            rejected = ev.floor_rejects(idx, q.question, spec.mode)
            good = (not rejected) if q.gold_facts else rejected
            note(f"{tag}{kind}_{'kept' if q.gold_facts else 'rejected'}_{q.split}", good)
            if q.gold_facts and not tag:
                for variant, on in (("floor_on", True), ("floor_off", False)):
                    value = ev.recall_at_5(
                        shipped[role], role_evals[role], q, spec.mode, apply_floor=on
                    )
                    recalls[f"{variant}.{q.split}.{q.kind}"].append(value)
                    if not kw:
                        recalls[f"{variant}.{q.split}.overall"].append(value)
            if q.gold_facts and not kw:
                ranked = ev.gold_is_judged(indexes[role], role_evals[role], q, spec.mode)
                note(f"{tag}answerable_{'ranked' if ranked else 'unranked'}_kept_{q.split}", good)
            if not tag:
                out[f"case.{q.id}"] = 1.0 if good else 0.0
    for name, value in (
        ("min_relative_bm25", cal.floor.min_relative_bm25),
        ("min_cosine", cal.floor.min_cosine),
        ("min_coverage", cal.floor.min_coverage),
        ("min_semantic_relative", cal.floor.min_semantic_relative),
        ("dev_answerable_used", cal.answerable_used),
        ("dev_ranking_misses", cal.ranking_misses),
        ("dev_unanswerable_seen", cal.unanswerable_seen),
        ("dev_unanswerable_rejected", cal.unanswerable_rejected),
    ):
        out[f"floor.{name}"] = float(value)
    for role in ROLES:
        out[f"floor.{role}.dev_answerable_used"] = float(cal.roles[role].used)
        out[f"floor.{role}.dev_ranking_misses"] = float(cal.roles[role].misses)
    out.update(monotone_counts(shipped, questions))
    for name, values in sorted(recalls.items()):
        out[f"recall_at_5.{name}"] = round(sum(values) / len(values), 4)
        out[f"recall_at_5.{name}_n"] = float(len(values))
    for name, (hits, n) in sorted(tallies.items()):
        out[name] = round(hits / n, 4) if n else 0.0
        out[f"{name}_n"] = float(n)
    return out, cal


def monotone_queries(
    indexes: dict[Role, RoleIndex], questions: Sequence[Question]
) -> tuple[dict[Role, list[str]], dict[Role, list[str]]]:
    """(question texts, generated keyword queries), each listed under every role."""
    texts = list(dict.fromkeys(q.question for q in questions))
    generated = {role: ev.generated_keyword_queries(index) for role, index in indexes.items()}
    return {role: texts for role in indexes}, generated


def monotone_counts(
    indexes: dict[Role, RoleIndex], questions: Sequence[Question]
) -> dict[str, float]:
    """How often a role that sees all the passages of a narrower role gets 'not found' where the
    narrower role gets hits (it must be never), over every eval question and the generated
    keyword queries, include_superseded off and on."""
    asked, generated = monotone_queries(indexes, questions)
    out: dict[str, float] = {}
    groups: tuple[tuple[str, Mapping[Role, Sequence[str]]], ...] = (
        ("questions", asked),
        ("generated", generated),
    )
    for name, by_role in groups:
        res = ev.check_monotone(indexes, by_role)
        out[f"monotone.{name}.pairs"] = float(res.pairs)
        out[f"monotone.{name}.comparisons"] = float(res.comparisons)
        out[f"monotone.{name}.narrow_answers"] = float(res.narrow_answers)
        out[f"monotone.{name}.violations"] = float(len(res.violations))
    for role, index in indexes.items():
        for label, wanted in (("single", False), ("pair", True)):
            subset = [q for q in generated[role] if (" " in q) == wanted]
            missed = sum(ev.floor_rejects(index, q, index.meta.default_mode) for q in subset)
            out[f"generated.{role}.{label}_n"] = float(len(subset))
            out[f"generated.{role}.{label}_not_found"] = float(missed)
    return out


# --------------------------------------------------------------------------------- the run
def git_commit() -> str:
    try:
        run = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return run.stdout.strip() if run.returncode == 0 else ""


def chosen_label(method: str, dims: int) -> str:
    return f"{method}@{dims}" if method in ("lsa", "hybrid_lsa") else method


def parse_label(label: str) -> tuple[str, int]:
    name, _, dims = label.partition("@")
    return name, int(dims) if dims else 128


def pick_dims(scores: Scores, by_id: dict[str, Question], method: str) -> int:
    """Dev paraphrase recall@5 decides, fewer dimensions win a tie."""
    best: tuple[float, int] | None = None
    for dims in config.LSA_DIMS_CANDIDATES:
        value = round(split_recall(scores[f"{method}@{dims}"], by_id, "dev", "paraphrase"), 6)
        if best is None or value > best[0]:
            best = (value, dims)
    assert best is not None
    return best[1]


def run(corpus_dir: Path, today: str, log: Any = print) -> dict[str, Any]:
    questions = load_questions()
    floor_questions = questions + ev.load_keyword_questions()
    facts = load_facts()
    by_id = {q.id: q for q in questions}
    log("parsing the corpus")
    parsed = parse_corpus(corpus_dir)
    docs, chunks = chunk_corpus(parsed, config.CHUNK_WORDS)
    role_evals = role_evals_for(docs, chunks, floor_questions, facts)
    log(f"{len(docs)} documents, {len(chunks)} chunks, {len(questions)} questions")

    specs = ev.all_specs()
    scores = score_all(docs, chunks, questions, role_evals, specs, log)

    # dimensions per LSA family, on dev; then the five methods
    lsa_dims = {m: pick_dims(scores, by_id, m) for m in ("lsa", "hybrid_lsa")}
    method_label = {
        "bm25": "bm25",
        "ngram": "ngram",
        "hybrid_ngram": "hybrid_ngram",
        "lsa": f"lsa@{lsa_dims['lsa']}",
        "hybrid_lsa": f"hybrid_lsa@{lsa_dims['hybrid_lsa']}",
    }
    dev_overall = {
        m: split_recall(scores[lab], by_id, "dev", None) for m, lab in method_label.items()
    }
    dev_para = {
        m: split_recall(scores[lab], by_id, "dev", "paraphrase") for m, lab in method_label.items()
    }
    chosen, reason = ev.choose_method(dev_overall, dev_para)
    chosen_spec = ev.spec_for(chosen, lsa_dims.get(chosen, config.LSA_DIMS))
    label = method_label[chosen]
    log(f"chosen: {label}")

    all_labels = [s.label for s in specs]
    cells = aggregate(scores, questions, all_labels)
    results: dict[str, dict[str, dict[str, RetrievalCell]]] = dict(cells)
    for m, lab in method_label.items():
        results[m] = cells[lab]

    # stale hits, over every method and question
    top = [pid for per in scores.values() for s in per.values() for pid in s.ranked[: ev.TOP_K]]
    stale = sum(s.stale_hits for per in scores.values() for s in per.values())
    stale_rate = stale / len(top) if top else 0.0

    # BM25 misses on paraphrase questions (all splits), a separate line
    paraphrase = [q for q in questions if q.kind == "paraphrase"]
    miss_ids = [q.id for q in paraphrase if scores["bm25"][q.id].recall < 1.0]
    miss_recall: dict[str, float] = {
        m: round(sum(scores[lab][qid].recall for qid in miss_ids) / len(miss_ids), 4)
        if miss_ids
        else 0.0
        for m, lab in method_label.items()
    }
    miss_recall["n_questions"] = float(len(miss_ids))

    # chunk size comparison for the chosen method (dev overall recall@5)
    chunk_cmp: dict[str, float] = {}
    for words in (120, 180):
        c_docs, c_chunks = chunk_corpus(parsed, words)
        c_evals = role_evals_for(c_docs, c_chunks, questions, facts)
        c_scores = score_all(c_docs, c_chunks, questions, c_evals, [chosen_spec], lambda _m: None)
        chunk_cmp[str(words)] = round(
            split_recall(c_scores[chosen_spec.label], by_id, "dev", None), 4
        )
        del c_docs, c_chunks, c_evals, c_scores
        gc.collect()

    floor_acc, calibration = floor_report(docs, chunks, floor_questions, role_evals, chosen_spec)

    report = RetrievalReport(
        methods=list(ev.METHODS),
        results=results,
        chosen_method=label,
        chosen_reason=reason,
        dev_recall_at_5_chosen=round(dev_overall[chosen], 4),
        bm25_miss_subset_recall=miss_recall,
        floor_accuracy=floor_acc,
        stale_hit_rate=round(stale_rate, 6),
        chunk_words_comparison=chunk_cmp,
    )
    return {
        "report": report,
        "chosen": chosen,
        "chosen_spec": chosen_spec,
        "label": label,
        "dev_overall": dev_overall,
        "dev_paraphrase": dev_para,
        "lsa_dims": lsa_dims,
        "method_label": method_label,
        "miss_ids": miss_ids,
        "calibration": calibration,
        "questions": questions,
        "n_chunks": len(chunks),
        "n_docs": len(docs),
        "stale": (stale, len(top)),
        "scores": scores,
    }


# --------------------------------------------------------------------------------- outputs
def mapping_for(spec: ev.MethodSpec, method: str) -> tuple[str, int, str]:
    """(VECTOR_METHOD, LSA_DIMS, DEFAULT_MODE) for the chosen method. When BM25 wins the vector
    index is still shipped (the floor's semantic path and the vector mode use it); the vector
    method stays the n-gram one."""
    if method == "bm25":
        return "ngram", config.LSA_DIMS, "bm25"
    return spec.vector, spec.dims if spec.vector == "lsa" else config.LSA_DIMS, spec.mode


def write_config(path: Path, vector: str, dims: int, mode: str) -> bool:
    text = path.read_bytes().decode("utf-8")
    patterns = [
        (r"^VECTOR_METHOD: VectorMethod = [^\r\n]*", f'VECTOR_METHOD: VectorMethod = "{vector}"'),
        (r"^LSA_DIMS: int = [^\r\n]*", f"LSA_DIMS: int = {dims}"),
        (r"^DEFAULT_MODE: SearchMode = [^\r\n]*", f'DEFAULT_MODE: SearchMode = "{mode}"'),
    ]
    new = text
    for pattern, line in patterns:
        new, count = re.subn(pattern, line, new, count=1, flags=re.MULTILINE)
        if count != 1:
            raise RuntimeError(f"line not found in config.py: {pattern}")
    if new != text:
        path.write_bytes(new.encode("utf-8"))
    return new != text


def envelope(out: dict[str, Any], today: str, cfg_hash: str) -> EvalEnvelope:
    report: RetrievalReport = out["report"]
    return EvalEnvelope(
        kind="retrieval",
        date=today,
        commit=git_commit(),
        config_hash=cfg_hash,
        n=len(out["questions"]),
        command=COMMAND,
        payload=json.loads(report.model_dump_json()),
    )


def newest_result(results_dir: Path = RESULTS_DIR) -> Path:
    files = sorted(results_dir.glob(RESULT_GLOB))
    if not files:
        raise FileNotFoundError("no evals/results/retrieval-<date>.json yet")
    return files[-1]


def committed_dev_recall(results_dir: Path = RESULTS_DIR) -> tuple[float, str, Path]:
    path = newest_result(results_dir)
    env = EvalEnvelope.model_validate_json(path.read_text(encoding="utf-8"))
    rep = RetrievalReport.model_validate(env.payload)
    return rep.dev_recall_at_5_chosen, rep.chosen_method, path


def measure_shipped_dev_recall(index_dir: Path | None = None) -> float:
    """Overall dev recall@5 (by fact) of the committed role indexes in their own default mode,
    the number the full run stores as dev_recall_at_5_chosen. Reads data/index, no parsing."""
    questions = load_questions()
    facts = load_facts()
    dev = [q for q in questions if q.split == "dev"]
    values: list[ev.QuestionScore] = []
    for role in ROLES:
        index: RoleIndex = read_role_index(role, index_dir)
        role_eval = ev.RoleEval.build(role, list(index.docs.values()), index.chunks, dev, facts)
        if role_eval.unmatched_gold():
            raise SystemExit(
                f"gold facts missing from the {role} index: {role_eval.unmatched_gold()}"
            )
        mode = index.meta.default_mode
        spec = ev.MethodSpec("shipped", index.meta.vector_method, index.meta.vector_dims, mode)
        values.extend(ev.evaluate_questions(index, role_eval, dev, spec).values())
        del index
        gc.collect()
    return round(ev.mean_recall(values), 4)


# --------------------------------------------------------------------------------- the notes
def pct(stat: Any) -> str:
    return f"{stat.value:.2f} ({stat.lo:.2f} to {stat.hi:.2f}), n={stat.n}"


def table(
    report: RetrievalReport, split: str, metric: str, method_label: dict[str, str]
) -> list[str]:
    kinds = [*ev.KINDS_WITH_GOLD, "overall"]
    head = "| Method | " + " | ".join(KIND_LABEL.get(k, k) for k in kinds) + " |"
    rows = [head, "|---|" + "---|" * len(kinds)]
    for m in report.methods:
        cells = report.results[m][split]
        parts = []
        for k in kinds:
            cell = cells.get(k)
            parts.append("-" if cell is None else pct(getattr(cell, metric)))
        rows.append(f"| {method_label[m]} | " + " | ".join(parts) + " |")
    return rows


def render_notes(out: dict[str, Any], today: str) -> str:
    report: RetrievalReport = out["report"]
    questions: list[Question] = out["questions"]
    cal: ev.FloorCalibration = out["calibration"]
    fa = report.floor_accuracy
    n_dev = sum(q.split == "dev" for q in questions)
    n_test = len(questions) - n_dev
    gold = [q for q in questions if q.gold_facts]
    by_kind = {
        k: [sum(q.split == s and q.kind == k for q in gold) for s in ("dev", "test")]
        for k in ev.KINDS_WITH_GOLD
    }
    vec, dims, mode = mapping_for(out["chosen_spec"], out["chosen"])
    chosen_test = report.results[out["chosen"]]["test"]["overall"].recall_at_5
    lines: list[str] = [
        "# Vector choice",
        "",
        f"Generated by `{COMMAND}` on {today}. Every number below comes from that command and from "
        "`evals/results/retrieval-" + today + ".json`. Do not edit by hand.",
        "",
        "## What was compared",
        "",
        "These are lexical-statistical vectors, not neural embeddings. A visitor's query is encoded "
        "inside the hosted function with no API call, so the candidates are pure numpy:",
        "",
        "- `bm25`: the hand-written BM25 (k1 1.2, b 0.75).",
        "- `ngram`: hashed character 3 to 5 gram TF-IDF, cosine. Catches stems and typos, not synonyms.",
        "- `lsa`: TF-IDF then truncated SVD, 64, 128 or 256 dimensions fitted per role index. It only "
        "links words that co-occur in this small corpus.",
        "- `hybrid_ngram`, `hybrid_lsa`: reciprocal rank fusion (k = 60) of BM25 with the vector ranking.",
        "",
        f"Questions: {len(questions)} rows, {n_dev} dev and {n_test} test. The test split includes the "
        "4 held-out conflict questions that were written after the first questions file, after the "
        "conflict thresholds and after the dev and test split were drawn. Rows with gold facts "
        "(dev, test): "
        + ", ".join(f"{KIND_LABEL[k]} {a}, {b}" for k, (a, b) in by_kind.items())
        + ". Unanswerable rows and the unauthorised half of each restricted pair have no gold fact; "
        "they are judged by the floor (below), not by recall.",
        "",
        "Metrics, over the top 5 passages of each question, the evidence floor switched off: "
        "recall@5 counts gold facts found (a fact once, however many passages hold it); precision@5 "
        "counts passages that contain a gold fact no higher passage held, divided by 5 (so a question "
        "with one gold fact scores at most 0.2); MRR is 1 over the rank of the first passage with a "
        "gold fact, searched to rank 10. Intervals are 95 percent bootstrap intervals, 1,000 resamples "
        "over questions, fixed seed. A passage holds a fact when the letters and digits of the fact "
        "sentence occur in the passage (the answer checker's reduced stream).",
        "",
        "## Decision rule (written before the results)",
        "",
        "Among methods whose overall dev recall@5 is at most 0.02 below BM25's, take the highest dev "
        "recall@5 on the paraphrase kind. Ties go to the simpler method in this order: bm25, ngram, "
        "hybrid_ngram, lsa, hybrid_lsa. LSA dimensions are chosen on dev by the same paraphrase "
        "recall, fewer dimensions on a tie. The test split decides nothing.",
        "",
        f"Result: **{report.chosen_method}**. {report.chosen_reason}",
        "",
        f'Shipped configuration: `VECTOR_METHOD = "{vec}"`, `LSA_DIMS = {dims}`, `DEFAULT_MODE = "{mode}"`. '
        f"Overall dev recall@5 of the choice: {report.dev_recall_at_5_chosen:.4f} (CI recomputes it "
        "and fails on a difference above 0.005).",
        "",
        f"On the test split the choice has overall recall@5 {pct(chosen_test)}; BM25 has "
        f"{report.results['bm25']['test']['overall'].recall_at_5.value:.2f}.",
    ]
    base_cell = report.results["bm25"]["test"]["overall"].recall_at_5
    ahead = [
        m
        for m in report.methods
        if m != "bm25" and report.results[m]["test"]["overall"].recall_at_5.value > base_cell.value
    ]
    hybrids_ahead = [m for m in ahead if m.startswith("hybrid")]
    if not hybrids_ahead:
        lines += [
            "",
            "**Headline: a null result.** Neither hybrid has a higher overall recall@5 than BM25 on the "
            "test split.",
        ]
    else:
        lines += [
            "",
            f"On the test split {', '.join(hybrids_ahead)} has a higher point estimate of overall "
            "recall@5 than BM25.",
        ]
    if ahead:
        outside = [
            m for m in ahead if report.results[m]["test"]["overall"].recall_at_5.lo > base_cell.hi
        ]
        lines += [
            "",
            "Methods with a higher test point estimate than BM25: "
            + ", ".join(
                f"{out['method_label'][m]} ({report.results[m]['test']['overall'].recall_at_5.value:.2f})"
                for m in ahead
            )
            + ". "
            + (
                "None of the intervals is clear of BM25's"
                if not outside
                else f"Clear of BM25's interval: {', '.join(outside)}"
            )
            + f" (BM25 {pct(base_cell)}). These methods were not chosen on the test split and the "
            "decision does not change with it.",
        ]
    else:
        lines += ["", "No method has a higher overall test recall@5 than BM25."]
    lines += ["", "## Recall@5, dev split", ""] + table(
        report, "dev", "recall_at_5", out["method_label"]
    )
    lines += ["", "## Recall@5, test split", ""] + table(
        report, "test", "recall_at_5", out["method_label"]
    )
    lines += ["", "## Precision@5, dev split", ""] + table(
        report, "dev", "precision_at_5", out["method_label"]
    )
    lines += ["", "## Precision@5, test split", ""] + table(
        report, "test", "precision_at_5", out["method_label"]
    )
    lines += ["", "## MRR, dev split", ""] + table(report, "dev", "mrr", out["method_label"])
    lines += ["", "## MRR, test split", ""] + table(report, "test", "mrr", out["method_label"])
    dim_rows = [
        "| LSA dimensions | lsa dev paraphrase | hybrid_lsa dev paraphrase | lsa dev overall | hybrid_lsa dev overall |",
        "|---|---|---|---|---|",
    ]
    for d in config.LSA_DIMS_CANDIDATES:
        a = report.results[f"lsa@{d}"]["dev"]
        b = report.results[f"hybrid_lsa@{d}"]["dev"]
        dim_rows.append(
            f"| {d} | {a['paraphrase'].recall_at_5.value:.2f} | {b['paraphrase'].recall_at_5.value:.2f} | "
            f"{a['overall'].recall_at_5.value:.2f} | {b['overall'].recall_at_5.value:.2f} |"
        )
    lines += ["", "## LSA dimensions (dev recall@5)", ""] + dim_rows
    miss = report.bm25_miss_subset_recall
    n_miss = int(miss.get("n_questions", 0))
    lines += [
        "",
        "## Separate line, not used in the decision: paraphrase questions BM25 misses",
        "",
        f"{n_miss} of the {len([q for q in questions if q.kind == 'paraphrase'])} blind paraphrase "
        "questions (dev and test together) have no gold fact in BM25's top 5. A vector method can only "
        "gain on this subset, by construction, so the figures below say how much of that room each "
        "method uses, not how good the method is overall. Recall@5 on these questions:",
        "",
        "| Method | Recall@5 |",
        "|---|---|",
    ]
    lines += [f"| {m} | {miss[m]:.2f} |" for m in report.methods]
    lines += [
        "",
        "## Chunk size, stale hits",
        "",
        f"Overall dev recall@5 of the choice with 120 word chunks: {report.chunk_words_comparison['120']:.4f}; "
        f"with 180 word chunks (shipped): {report.chunk_words_comparison['180']:.4f}.",
        f"Stale-hit rate (top-5 hits that come from a document the role's relations mark superseded, "
        f"default ranking, every method and question): {out['stale'][0]} of {out['stale'][1]}.",
        "",
        "## Evidence floor",
        "",
        "One floor for every role, calibrated once with `calibrate_floor` on the dev questions of "
        "all four roles together (the original dev questions and the keyword questions of "
        "`evals/keyword_questions.jsonl`): the largest minimums that keep every passage that holds "
        "a gold fact found in the top 5 without the floor (one input per gold fact, so a "
        "multi-fact question keeps all its facts). The statistics the signals are computed from "
        "(idf, average length, vocabulary) stay per role index. Then each unanswerable and "
        "restricted-for-role question is run through `search` with the floor on; a pass means the "
        "response is the standard not-found response (answerable questions pass when they are kept). "
        "The test split is only measured.",
        "",
        "| Group | Dev | Test | Dev, uncalibrated default floor | Test, uncalibrated default floor |",
        "|---|---|---|---|---|",
    ]
    for key, text in (
        ("unanswerable_rejected", "unanswerable rejected"),
        ("restricted_unauthorised_rejected", "restricted, unauthorised role, rejected"),
        ("answerable_kept", "answerable kept"),
        ("answerable_ranked_kept", "answerable kept, a gold fact in the top 5 without the floor"),
        ("answerable_unranked_kept", "answerable kept, no gold fact in the top 5 (ranking miss)"),
        ("keyword_answerable_kept", "keyword queries (1 to 3 words), answerable, kept"),
        ("keyword_unanswerable_rejected", "keyword queries, no answer in the documents, rejected"),
    ):
        cells = []
        for prefix in ("", "default_floor."):
            for split in ("dev", "test"):
                v = fa.get(f"{prefix}{key}_{split}")
                n = int(fa.get(f"{prefix}{key}_{split}_n", 0))
                cells.append("-" if v is None else f"{v * n:.0f} of {n}")
        lines.append(f"| {text} | " + " | ".join(cells) + " |")
    rec_rows = [
        "",
        "Recall@5 by fact with the floor on, as a caller sees it with k=5 (passages below the floor "
        "are removed, so passages from ranks 6 to 10 can move up), against the floor-off numbers "
        "above. On dev the floor cannot lose a fact the ranking found, by construction; on test it can. "
        "The keyword row is not part of the overall figure:",
        "",
        "| Kind | Dev, floor off | Dev, floor on | Test, floor off | Test, floor on |",
        "|---|---|---|---|---|",
    ]
    for kind in (*ev.KINDS_WITH_GOLD, "keyword", "overall"):
        cells = []
        for split in ("dev", "test"):
            for variant in ("floor_off", "floor_on"):
                v = fa.get(f"recall_at_5.{variant}.{split}.{kind}")
                n = int(fa.get(f"recall_at_5.{variant}.{split}.{kind}_n", 0))
                cells.append("-" if v is None else f"{v:.2f} (n={n})")
        rec_rows.append(f"| {KIND_LABEL.get(kind, kind)} | " + " | ".join(cells) + " |")
    lines += rec_rows
    lines += [
        "",
        f"The shared minimums: relative BM25 {cal.floor.min_relative_bm25:.6f}, cosine "
        f"{cal.floor.min_cosine:.6f}, coverage {cal.floor.min_coverage:.2f}, and the relative BM25 "
        f"a passage needs before its cosine counts {cal.floor.min_semantic_relative:.6f}. The "
        "calibration used "
        f"{cal.answerable_used} answerable dev questions ({cal.ranking_misses} ranking misses left "
        f"out) and {cal.unanswerable_seen} dev questions without an answer, of which the floor "
        f"rejects {cal.unanswerable_rejected}.",
        "",
        "| Role | answerable dev questions used | ranking misses |",
        "|---|---|---|",
    ]
    for role in ROLES:
        lines.append(f"| {role} | {cal.roles[role].used} | {cal.roles[role].misses} |")
    lines += [
        "",
        "A role that sees every passage of a narrower role must not get not-found where the "
        "narrower one gets hits. Counted over every eval question and over generated keyword "
        "queries, with superseded documents excluded and included, for every nested pair of roles "
        "(narrower answers, wider answers too):",
        "",
        "| Queries | Pairs | Cases run | Narrower role answers | Violations |",
        "|---|---|---|---|---|",
    ]
    for name in ("questions", "generated"):
        lines.append(
            f"| {name} | {int(fa[f'monotone.{name}.pairs'])} | "
            f"{int(fa[f'monotone.{name}.comparisons'])} | "
            f"{int(fa[f'monotone.{name}.narrow_answers'])} | "
            f"{int(fa[f'monotone.{name}.violations'])} |"
        )
    lines += [
        "",
        "Generated keyword queries (every word of three or more letters in at least three passages "
        "of the role, and up to 300 pairs of neighbouring words that occur in two passages), "
        "asked as that role with the floor on: how many get not found although the role holds "
        "passages with the words:",
        "",
        "| Role | One word, not found | Two words, not found |",
        "|---|---|---|",
    ]
    for role in ROLES:
        cells = [
            f"{int(fa[f'generated.{role}.{label}_not_found'])} of {int(fa[f'generated.{role}.{label}_n'])}"
            for label in ("single", "pair")
        ]
        lines.append(f"| {role} | " + " | ".join(cells) + " |")
    failures = sorted(
        qid.removeprefix("case.") for qid, v in fa.items() if qid.startswith("case.") and v == 0.0
    )
    lines += [
        "",
        "Questions on which the shipped floor does not behave as intended (per-question list in the "
        "result file under `floor_accuracy`, keys `case.<id>`): "
        + (", ".join(failures) if failures else "none")
        + ".",
        "",
        "## Weaknesses of this evaluation",
        "",
        "- **Small n.** A kind has between 2 and about 12 questions in a split, so the intervals are "
        "wide (the tables print them) and most differences between methods are inside them.",
        "- **Same author on the document side.** The corpus and the author-written questions come from "
        "one author; only the 12 paraphrase questions were generated blind, one per fact, by a model "
        "that saw only the fact sentence. The paraphrase set was not filtered by how any method "
        "behaves on it.",
        "- **Synthetic data.** A gain or a loss here does not predict real documents: the corpus is "
        f"{out['n_docs']} invented documents, {out['n_chunks']} passages over four role indexes.",
        "- **Not neural.** `ngram` and `lsa` are lexical-statistical. LSA only links words that "
        "co-occur in this corpus. Neither understands a synonym it has not seen next to its partner.",
        "- **Gold by text match.** A passage counts when it contains the fact sentence. A passage that "
        "answers the question in other words is not counted, which understates every method.",
        "- **The floor is calibrated on a few dev questions.** The weakest answerable dev question "
        "sets each minimum (see the table above). The unanswerable questions "
        "share vocabulary with real documents on purpose, so a floor that keeps all answerable dev "
        "questions cannot be expected to reject them; the abstention claim for those rests on the "
        "answer checker, not on retrieval.",
        "- **Platform.** LSA depends on the SVD of the platform's linear algebra library. The committed "
        "indexes and numbers were produced on Windows.",
    ]
    return "\n".join(lines) + "\n"


def write_outputs(
    out: dict[str, Any], today: str, results_dir: Path, doc_path: Path | None
) -> Path:
    env = envelope(out, today, config.config_hash())
    # validate what is written against the typed contract
    RetrievalReport.model_validate(env.payload)
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"retrieval-{today}.json"
    path.write_text(
        json.dumps(json.loads(env.model_dump_json()), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    if doc_path is not None:
        doc_path.write_text(render_notes(out, today), encoding="utf-8", newline="\n")
    return path


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--fast", action="store_true", help="CI check on the committed indexes only")
    ap.add_argument("--corpus", type=Path, default=config.CORPUS_DIR)
    ap.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--no-write-config", action="store_true")
    ap.add_argument("--no-notes", action="store_true", help="do not write docs/vector-choice.md")
    args = ap.parse_args(argv)

    if args.fast:
        committed, label, path = committed_dev_recall(args.results_dir)
        measured = measure_shipped_dev_recall()
        diff = abs(measured - committed)
        print(
            f"committed ({path.name}, {label}): {committed:.4f}; measured on data/index: {measured:.4f}"
        )
        if diff > FAST_TOLERANCE:
            print(f"FAIL: differs by {diff:.4f}, more than {FAST_TOLERANCE}")
            return 1
        print("ok")
        return 0

    out = run(args.corpus, args.date)
    vec, dims, mode = mapping_for(out["chosen_spec"], out["chosen"])
    if not args.no_write_config:
        changed = write_config(CONFIG_PATH, vec, dims, mode)
        print(f"config.py {'updated' if changed else 'already holds'}: {vec}, {dims}, {mode}")
    config.VECTOR_METHOD, config.LSA_DIMS, config.DEFAULT_MODE = vec, dims, mode  # type: ignore[assignment]
    path = write_outputs(out, args.date, args.results_dir, None if args.no_notes else DOC_PATH)
    report: RetrievalReport = out["report"]
    print(f"wrote {path}")
    print(f"chosen: {report.chosen_method}; dev recall@5 {report.dev_recall_at_5_chosen}")
    print(f"stale hit rate: {report.stale_hit_rate}")
    for key in sorted(report.floor_accuracy):
        if not key.startswith(("case.", "floor.")):
            print(f"  {key}: {report.floor_accuracy[key]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
