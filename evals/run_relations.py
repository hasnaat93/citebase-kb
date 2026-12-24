"""Conflict detector: fix the thresholds on the tuning pairs (plan 3.5, AC11, tuning half).

    python evals/run_relations.py --tune [--corpus DIR] [--no-write-config] [--results PATH]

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

The held-out pairs and the false-positive count over all other chunk pairs belong to the later
report; they are not computed here.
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
from corpus.spec import LOOKALIKE_PAIRS, TUNING_CONFLICT_PAIRS  # noqa: E402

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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--tune", action="store_true", help="search the grid and write the thresholds")
    ap.add_argument("--corpus", type=Path, help="a corpus folder without held-out paragraphs")
    ap.add_argument("--no-write-config", action="store_true")
    ap.add_argument("--results", type=Path, default=RESULTS_PATH)
    ap.add_argument("--config-path", type=Path, default=CONFIG_PATH)
    args = ap.parse_args()
    if not args.tune:
        ap.error("nothing to do: pass --tune")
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
