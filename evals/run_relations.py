"""Conflict detector: fix the thresholds on the tuning pairs (plan 3.5, AC11, tuning half).

    python evals/run_relations.py --tune [--corpus DIR] [--no-write-config] [--results PATH]
    python evals/run_relations.py --report [--corpus DIR] [--date YYYY-MM-DD] [--out-dir DIR]

Protocol. Only corpus.spec.TUNING_CONFLICT_PAIRS and corpus.spec.LOOKALIKE_PAIRS are consulted.
Unless --corpus is given, the corpus is generated in a temporary folder WITHOUT the held-out
paragraphs (corpus.generate.generate(with_heldout=False)), so the result does not change when
corpus/content/heldout.py is added later: that is what makes `--tune` reproducible after the
thresholds were committed and the held-out pairs written. Nothing is read from corpus/out.

For each of the four roles the detector's candidates are computed inside that role's visible set
(vectors fitted on it with config.RELATIONS_VECTOR_METHOD). Then a small grid is searched:
cosine_min in 0.20 .. 0.90 step 0.05, min_shared_topic_terms in 1 .. 12. A grid point is feasible
when, in EVERY role, each tuning pair is found with the planted values (a candidate between the two
documents whose differing values are the authored ones) and no look-alike pair is flagged (any
candidate between the two documents). The chosen point is the loosest feasible one: the lowest
cosine_min, then the lowest min_shared_topic_terms. The two values are written to
src/citebase/config.py (nothing else in that file) and the full grid to
evals/results/relations-tuning.json. If no point is feasible the file says so, config.py is left
alone and the exit code is 1: the content is not bent to make it work.

The held-out pairs and the false-positive count over all other chunk pairs belong to --report; they
are not computed by --tune.

--report (AC11, held-out half). Reads the committed corpus (corpus/out, with the held-out
paragraphs) and the thresholds in config.py, and changes nothing but its own result file
evals/results/relations-<date>.json (an EvalEnvelope, kind "relations", payload RelationsReport).
For every role the detector runs on that role's visible documents exactly as the index build does.
It lists: tuning pairs found (of 3), held-out pairs found (of 4), look-alikes wrongly flagged, every
flagged chunk pair that is not a planted pair found with its planted values (the false-positive
list, each with its documents and differing values, for human review) and the superseded documents
found, declared and by rule. A pair counts as found when, in every role that sees both documents,
the detector flags it with the planted values. No precision or recall figure is produced. For each
held-out pair the command also prints, per role, why it was or was not flagged (the cosine of the
two passages that hold the paragraphs, their shared topic terms, the differing values and the
thresholds): that table is printed, not stored, because the payload model has no field for it.
"""

from __future__ import annotations

import argparse
import gc
import json
import re
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from citebase import config  # noqa: E402
from citebase.config import ROLES, Role  # noqa: E402
from citebase.ingest.build import load_corpus, visible_documents  # noqa: E402
from citebase.ingest.relations import (  # noqa: E402
    ConflictCandidate,
    conflict_candidates,
    fit_relation_vectors,
    supersession_links,
)
from corpus.spec import HELDOUT_CONFLICT_DOCS, LOOKALIKE_PAIRS, TUNING_CONFLICT_PAIRS  # noqa: E402

RESULTS_PATH = ROOT / "evals" / "results" / "relations-tuning.json"
CONFIG_PATH = ROOT / "src" / "citebase" / "config.py"
COMMAND = "python evals/run_relations.py --tune"

GRID_COSINE = tuple(round(0.20 + 0.05 * i, 2) for i in range(15))  # 0.20 .. 0.90
GRID_SHARED = tuple(range(1, 13))

# What each tuning pair is about: the two values the authors planted (unit-qualified, as
# relations.differing_values prints them). A candidate between the two documents counts as the
# planted conflict only when it reports these values.
PLANTED_VALUES: dict[tuple[str, str], frozenset[str]] = {
    ("KB-001", "KB-002"): frozenset({"10 min", "7 min"}),  # A: door-open alarm threshold
    ("KB-018", "KB-024"): frozenset({"2025-09-30", "2025-12-31"}),  # B: Telemetry API v1 sunset
    ("KB-014", "KB-016"): frozenset({"180 day", "90 day"}),  # C: delivery photo retention
}


# The held-out pairs: the two facts that sit in the added paragraphs and the values they state.
# Written down from corpus/content/heldout.py, never read from a detector result.
HELDOUT_FACTS: dict[tuple[str, str], tuple[str, str]] = {
    ("KB-005", "KB-020"): ("F-KB005-91", "F-KB020-91"),
    ("KB-009", "KB-017"): ("F-KB009-92", "F-KB017-91"),
    ("KB-021", "KB-022"): ("F-KB021-91", "F-KB022-91"),
    ("KB-008", "KB-010"): ("F-KB008-91", "F-KB010-91"),
}
HELDOUT_VALUES: dict[tuple[str, str], frozenset[str]] = {
    ("KB-005", "KB-020"): frozenset({"20 min", "30 min"}),
    ("KB-009", "KB-017"): frozenset({"30 day", "90 day"}),
    ("KB-021", "KB-022"): frozenset({"8", "5"}),
    ("KB-008", "KB-010"): frozenset({"30 min", "15 min"}),
}


def _pair_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def _matches_planted(pair: tuple[str, str], cand: ConflictCandidate) -> bool:
    wanted = PLANTED_VALUES[pair]
    return any({d.a, d.b} == wanted for d in cand.differing)


class RoleCandidates:
    """Candidates of one role, kept with the doc ids so the grid can be evaluated quickly."""

    def __init__(self, role: Role, doc_ids: set[str]) -> None:
        self.role = role
        self.doc_ids = doc_ids
        self.rows: list[
            tuple[tuple[str, str], ConflictCandidate, bool]
        ] = []  # (docs, cand, planted)
        self.named: list[tuple[tuple[str, str], ConflictCandidate]] = []  # dropped by naming rule

    def pair_best(self, pair: tuple[str, str], planted: bool) -> ConflictCandidate | None:
        best: ConflictCandidate | None = None
        for docs, cand, hit in self.rows:
            if (
                docs == pair
                and (hit or not planted)
                and (best is None or cand.cosine > best.cosine)
            ):
                best = cand
        return best


def collect(corpus_dir: Path) -> tuple[list[RoleCandidates], dict[str, int]]:
    docs, chunks = load_corpus(corpus_dir)
    out: list[RoleCandidates] = []
    for role in ROLES:
        vis_docs, vis_chunks = visible_documents(role, docs, chunks)
        links = supersession_links(vis_docs)
        vectors = fit_relation_vectors(vis_chunks)
        try:
            kept = conflict_candidates(
                vis_docs, vis_chunks, vectors, links, min_cosine=GRID_COSINE[0]
            )
            everything = conflict_candidates(
                vis_docs, vis_chunks, vectors, links, min_cosine=GRID_COSINE[0], drop_named=False
            )
        finally:
            del vectors
            gc.collect()
        rc = RoleCandidates(role, {d.control.doc_id for d in vis_docs})
        for cand in kept:
            pair = _pair_key(vis_chunks[cand.a].doc_id, vis_chunks[cand.b].doc_id)
            rc.rows.append((pair, cand, pair in PLANTED_VALUES and _matches_planted(pair, cand)))
        kept_keys = {(c.a, c.b) for c in kept}
        for cand in everything:
            if (cand.a, cand.b) not in kept_keys:
                rc.named.append(
                    (_pair_key(vis_chunks[cand.a].doc_id, vis_chunks[cand.b].doc_id), cand)
                )
        out.append(rc)
    return out, {"documents": len(docs), "chunks": len(chunks)}


def evaluate(
    roles: Sequence[RoleCandidates], cosine_min: float, shared: int
) -> tuple[dict[str, int], dict[str, int], int]:
    """Per role: tuning pairs found, look-alikes flagged, and all flagged chunk pairs."""
    found: dict[str, int] = {}
    flagged: dict[str, int] = {}
    total = 0
    for rc in roles:
        passing = [
            (pair, hit)
            for pair, cand, hit in rc.rows
            if cand.cosine >= cosine_min and cand.shared_terms >= shared
        ]
        found[rc.role] = sum(
            1
            for p in TUNING_CONFLICT_PAIRS
            if any(pr == _pair_key(*p) and hit for pr, hit in passing)
        )
        flagged[rc.role] = sum(
            1 for p in LOOKALIKE_PAIRS if any(pr == _pair_key(*p) for pr, _ in passing)
        )
        total = max(total, len(passing))
    return found, flagged, total


def _diagnostics(roles: Sequence[RoleCandidates]) -> dict[str, object]:
    """Where each pair sits: the best candidate cosine and its shared terms, per role."""
    tuning: dict[str, dict[str, object]] = {}
    for p in TUNING_CONFLICT_PAIRS:
        key = _pair_key(*p)
        per_role: dict[str, object] = {}
        for rc in roles:
            best = rc.pair_best(key, planted=True)
            per_role[rc.role] = (
                None if best is None else {"cosine": best.cosine, "shared_terms": best.shared_terms}
            )
        tuning["/".join(key)] = per_role
    look: dict[str, dict[str, object]] = {}
    for p in LOOKALIKE_PAIRS:
        key = _pair_key(*p)
        per_role = {}
        for rc in roles:
            kept = rc.pair_best(key, planted=False)
            dropped = [c for pair, c in rc.named if pair == key]
            top_named = max(dropped, key=lambda c: c.cosine) if dropped else None
            per_role[rc.role] = {
                "best_candidate": None
                if kept is None
                else {"cosine": kept.cosine, "shared_terms": kept.shared_terms},
                "best_candidate_dropped_for_naming_the_other_document": None
                if top_named is None
                else {"cosine": top_named.cosine, "shared_terms": top_named.shared_terms},
            }
        look["/".join(key)] = per_role
    return {"tuning_pairs": tuning, "look_alikes": look}


def tune(corpus_dir: Path) -> dict[str, object]:
    roles, sizes = collect(corpus_dir)
    grid: list[dict[str, object]] = []
    feasible: list[tuple[float, int]] = []
    n_tuning = len(TUNING_CONFLICT_PAIRS)
    for cosine_min in GRID_COSINE:
        for shared in GRID_SHARED:
            found, flagged, total = evaluate(roles, cosine_min, shared)
            ok = all(v == n_tuning for v in found.values()) and all(
                v == 0 for v in flagged.values()
            )
            if ok:
                feasible.append((cosine_min, shared))
            grid.append(
                {
                    "cosine_min": cosine_min,
                    "min_shared_topic_terms": shared,
                    "tuning_pairs_found_min_over_roles": min(found.values()),
                    "look_alikes_flagged_max_over_roles": max(flagged.values()),
                    "flagged_chunk_pairs_max_over_roles": total,
                    "feasible": ok,
                }
            )
    chosen = min(feasible) if feasible else None
    result: dict[str, object] = {
        "command": COMMAND,
        "what": (
            "Conflict thresholds fixed on the tuning pairs and look-alikes only. The corpus is the "
            "one without the held-out paragraphs."
        ),
        "vector_method": config.RELATIONS_VECTOR_METHOD,
        "as_of_date": config.AS_OF_DATE,
        "corpus": sizes,
        "tuning_pairs": [list(p) for p in TUNING_CONFLICT_PAIRS],
        "look_alike_pairs": [list(p) for p in LOOKALIKE_PAIRS],
        "planted_values": {"/".join(k): sorted(v) for k, v in PLANTED_VALUES.items()},
        "roles": list(ROLES),
        "grid": {"cosine_min": list(GRID_COSINE), "min_shared_topic_terms": list(GRID_SHARED)},
        "rule": (
            "feasible = in every role all tuning pairs found with the planted values and no "
            "look-alike flagged; chosen = lowest cosine_min, then lowest min_shared_topic_terms"
        ),
        "feasible_points": len(feasible),
        "chosen": None
        if chosen is None
        else {"cosine_min": chosen[0], "min_shared_topic_terms": chosen[1]},
        "diagnostics": _diagnostics(roles),
        "grid_results": grid,
    }
    if chosen is not None:
        found, flagged, total = evaluate(roles, *chosen)
        result["at_chosen"] = {
            "tuning_pairs_found": found,
            "look_alikes_flagged": flagged,
            "flagged_chunk_pairs_in_tuning_corpus_max_over_roles": total,
        }
        # Not tuned: how far the chosen point is from each side, so a reader sees the margin.
        feasible_cos = sorted({c for c, _ in feasible})
        result["feasible_cosine_values"] = feasible_cos
        result["feasible_shared_values_at_chosen_cosine"] = sorted(
            s for c, s in feasible if c == chosen[0]
        )
        saved = (config.CONFLICT_COSINE_MIN, config.CONFLICT_MIN_SHARED_TOPIC_TERMS)
        config.CONFLICT_COSINE_MIN, config.CONFLICT_MIN_SHARED_TOPIC_TERMS = chosen
        result["relations_config_hash"] = config.relations_config_hash()
        config.CONFLICT_COSINE_MIN, config.CONFLICT_MIN_SHARED_TOPIC_TERMS = saved
    return result


def write_config(path: Path, cosine_min: float, shared: int) -> bool:
    """Replace the two threshold lines in config.py (line endings kept). True if the file changed."""
    text = path.read_bytes().decode("utf-8")
    patterns = [
        (
            r"^CONFLICT_COSINE_MIN: float \| None = [^\r\n]*",
            f"CONFLICT_COSINE_MIN: float | None = {cosine_min!r}",
        ),
        (
            r"^CONFLICT_MIN_SHARED_TOPIC_TERMS: int \| None = [^\r\n]*",
            f"CONFLICT_MIN_SHARED_TOPIC_TERMS: int | None = {shared!r}",
        ),
    ]
    new = text
    for pattern, line in patterns:
        new, count = re.subn(pattern, line, new, count=1, flags=re.MULTILINE)
        if count != 1:
            raise RuntimeError(f"threshold line not found in config.py: {pattern}")
    if new != text:
        path.write_bytes(new.encode("utf-8"))
    return new != text


# ------------------------------------------------------------------------------------ --report
def _fact_sentence(facts: dict[str, dict[str, object]], fact_id: str) -> str:
    return str(facts[fact_id]["sentence"])


def _show_values(diff: Sequence[object]) -> str:
    return "; ".join(f"{d.a} vs {d.b}" for d in diff)  # type: ignore[attr-defined]


def report(corpus_dir: Path, facts_path: Path | None = None) -> dict[str, object]:
    """AC11 report for the corpus in `corpus_dir` with the configured thresholds. Returns the
    RelationsReport fields plus `heldout_diagnostics` (per pair and role; printed, not stored)."""
    from citebase.answer.numbers import extract_number_units
    from citebase.ingest.relations import differing_values, topic_terms
    from citebase.retrieval.evaluate import stream

    cos_min, shared_min = config.CONFLICT_COSINE_MIN, config.CONFLICT_MIN_SHARED_TOPIC_TERMS
    if cos_min is None or shared_min is None:
        raise SystemExit("the conflict thresholds are not tuned: run --tune first")
    facts = json.loads((facts_path or config.FACTS_PATH).read_text(encoding="utf-8"))
    docs, chunks = load_corpus(corpus_dir)
    planted: dict[tuple[str, str], frozenset[str]] = {
        **{k: v for k, v in PLANTED_VALUES.items()},
        **HELDOUT_VALUES,
    }
    tuning_keys = [_pair_key(*p) for p in TUNING_CONFLICT_PAIRS]
    heldout_keys = [_pair_key(*p) for p in HELDOUT_CONFLICT_DOCS]
    look_keys = [_pair_key(*p) for p in LOOKALIKE_PAIRS]

    seen_by: dict[tuple[str, str], list[Role]] = {k: [] for k in (*tuning_keys, *heldout_keys)}
    found_in: dict[tuple[str, str], set[Role]] = {k: set() for k in seen_by}
    others: dict[tuple[str, str], dict[str, Any]] = {}  # (passage a, passage b) -> entry
    look_flagged: dict[str, set[str]] = {}
    superseded: set[str] = set()
    diagnostics: dict[str, dict[str, object]] = {}
    n_flagged = 0

    for role in ROLES:
        vis_docs, vis_chunks = visible_documents(role, docs, chunks)
        ids = {d.control.doc_id for d in vis_docs}
        links = supersession_links(vis_docs)
        for link in links:
            superseded.add(f"{link.old_doc} superseded by {link.new_doc} ({link.method})")
        vectors = fit_relation_vectors(vis_chunks)
        try:
            cands = conflict_candidates(vis_docs, vis_chunks, vectors, links, min_cosine=cos_min)
            for pair, (fa, fb) in HELDOUT_FACTS.items():
                if not set(pair) <= ids:
                    continue
                needles = [stream(_fact_sentence(facts, fa)), stream(_fact_sentence(facts, fb))]
                holders = [
                    next(i for i, c in enumerate(vis_chunks) if n in stream(c.text))
                    for n in needles
                ]
                ia, ib = holders
                ca, cb = vis_chunks[ia], vis_chunks[ib]
                diff = differing_values(
                    extract_number_units(ca.text), extract_number_units(cb.text)
                )
                diagnostics.setdefault("/".join(pair), {})[role] = {
                    "passages": [ca.passage_id, cb.passage_id],
                    "cosine": round(float(vectors[ia] @ vectors[ib]), 4),
                    "shared_topic_terms": len(topic_terms(ca.text) & topic_terms(cb.text)),
                    "differing_values": _show_values(diff),
                    "cosine_threshold": cos_min,
                    "shared_terms_threshold": shared_min,
                }
        finally:
            del vectors
            gc.collect()
        for key in seen_by:
            if set(key) <= ids:
                seen_by[key].append(role)
        for cand in cands:
            if cand.shared_terms < shared_min:
                continue
            n_flagged += 1
            a, b = vis_chunks[cand.a], vis_chunks[cand.b]
            pair = _pair_key(a.doc_id, b.doc_id)
            shown = _show_values(cand.differing)
            matched = pair in planted and any({d.a, d.b} == planted[pair] for d in cand.differing)
            if matched and pair in found_in:
                found_in[pair].add(role)
                continue
            entry = others.setdefault(
                (a.passage_id, b.passage_id),
                {
                    "docs": f"{a.doc_id}/{b.doc_id}",
                    "values": shown,
                    "cosine": cand.cosine,
                    "roles": [],
                },
            )
            entry["roles"].append(role)
            if pair in look_keys:
                look_flagged.setdefault("/".join(pair), set()).add(role)

    def found(key: tuple[str, str]) -> bool:
        return bool(seen_by[key]) and found_in[key] == set(seen_by[key])

    flagged_other = sorted(
        f"{e['docs']} ({p[0]} and {p[1]}): {e['values']}; cosine {e['cosine']}; "
        f"roles {', '.join(sorted(e['roles']))}"
        for p, e in others.items()
    )
    return {
        "config_hash": config.relations_config_hash(),
        "tuning_pairs_found": sum(found(k) for k in tuning_keys),
        "tuning_pairs_total": len(tuning_keys),
        "heldout_pairs_found": sum(found(k) for k in heldout_keys),
        "heldout_pairs_total": len(heldout_keys),
        "lookalikes_flagged": sorted(
            f"{k} (roles {', '.join(sorted(r))})" for k, r in look_flagged.items()
        ),
        "flagged_other_pairs": flagged_other,
        "superseded_found": sorted(superseded),
        "heldout_diagnostics": diagnostics,
        "roles_seeing_each_pair": {"/".join(k): list(v) for k, v in seen_by.items()},
        "roles_that_flagged_each_pair": {"/".join(k): sorted(v) for k, v in found_in.items()},
        "flagged_chunk_pairs_over_roles": n_flagged,
    }


def write_report(result: dict[str, object], today: str, results_dir: Path) -> Path:
    from citebase.models.evals import EvalEnvelope, RelationsReport

    fields = {k: v for k, v in result.items() if k in RelationsReport.model_fields}
    payload = RelationsReport.model_validate(fields)
    env = EvalEnvelope(
        kind="relations",
        date=today,
        commit=_git_commit(),
        config_hash=str(result["config_hash"]),
        n=int(payload.tuning_pairs_total) + int(payload.heldout_pairs_total),
        command="python evals/run_relations.py --report",
        payload=json.loads(payload.model_dump_json()),
    )
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"relations-{today}.json"
    path.write_text(
        json.dumps(json.loads(env.model_dump_json()), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


def _git_commit() -> str:
    import subprocess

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


def print_report(result: dict[str, object]) -> None:
    print(f"relations config hash: {result['config_hash']}")
    print(f"tuning pairs found: {result['tuning_pairs_found']} of {result['tuning_pairs_total']}")
    print(
        f"held-out pairs found: {result['heldout_pairs_found']} of {result['heldout_pairs_total']}"
    )
    look = result["lookalikes_flagged"]
    assert isinstance(look, list)
    print(f"look-alikes wrongly flagged: {len(look)} {look}")
    others = result["flagged_other_pairs"]
    assert isinstance(others, list)
    print(f"flagged pairs that are not a planted pair found (for review): {len(others)}")
    for line in others:
        print(f"  {line}")
    print("superseded found:")
    for line in result["superseded_found"]:  # type: ignore[attr-defined]
        print(f"  {line}")
    print("held-out pairs, per role (not stored in the result file):")
    diag = result["heldout_diagnostics"]
    assert isinstance(diag, dict)
    for pair, per_role in diag.items():
        for role, d in per_role.items():
            print(f"  {pair} as {role}: {d}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--tune", action="store_true", help="search the grid and write the thresholds")
    ap.add_argument("--report", action="store_true", help="AC11 report on the committed corpus")
    ap.add_argument("--date", default=None, help="date in the report file name (default: today)")
    ap.add_argument("--corpus", type=Path, help="a corpus folder without held-out paragraphs")
    ap.add_argument("--no-write-config", action="store_true")
    ap.add_argument("--results", type=Path, default=RESULTS_PATH)
    ap.add_argument(
        "--out-dir", type=Path, default=RESULTS_PATH.parent, help="where --report writes its file"
    )
    ap.add_argument("--config-path", type=Path, default=CONFIG_PATH)
    args = ap.parse_args()
    if args.report == args.tune:
        ap.error("pass exactly one of --tune and --report")
    if args.report:
        import datetime

        result = report(args.corpus or config.CORPUS_DIR)
        print_report(result)
        today = args.date or datetime.date.today().isoformat()
        print(f"wrote {write_report(result, today, args.out_dir)}")
        return 0
    if args.corpus is not None:
        result = tune(args.corpus)
    else:
        from corpus.generate import generate

        with tempfile.TemporaryDirectory() as tmp:
            generate(Path(tmp), with_heldout=False, parse_check=False)
            result = tune(Path(tmp))
    args.results.parent.mkdir(parents=True, exist_ok=True)
    args.results.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    chosen = result["chosen"]
    print(
        f"feasible grid points: {result['feasible_points']} of {len(GRID_COSINE) * len(GRID_SHARED)}"
    )
    if chosen is None:
        print("NO grid point finds every tuning pair and flags no look-alike. config.py untouched.")
        print(f"details: {args.results}")
        return 1
    assert isinstance(chosen, dict)
    print(
        f"chosen: cosine_min={chosen['cosine_min']} min_shared_topic_terms={chosen['min_shared_topic_terms']}"
    )
    print(f"at chosen: {result['at_chosen']}")
    print(f"relations config hash: {result['relations_config_hash']}")
    if not args.no_write_config:
        changed = write_config(
            args.config_path, chosen["cosine_min"], chosen["min_shared_topic_terms"]
        )
        print(f"config.py {'updated' if changed else 'already holds these values'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
