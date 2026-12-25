"""Run the permission checks without pytest and write the leakage result file (AC5, AC6a, AC6b,
AC7, AC12, AC21).

    python evals/run_leakage.py [--date YYYY-MM-DD] [--no-write]

It generates the corpus into a temporary folder, builds the four role indexes and the comparison
indexes (one per role, built after deleting the role's forbidden documents), then runs the same
check functions the integration tests use (tests/integration/leakage_helpers.py) and counts
cases and passes per suite:

  noninterference  AC5: searches, all five tools and the index files equal the rebuilt index
  canaries         AC6a: canaries and a fresh random token give the constant empty response
  id_uniformity    AC6a: forbidden, unknown and malformed ids look the same in the tools
  byte_scan        AC6a: no id, title, canary or passage id of an invisible document in the index
  title_topic      AC6b: title and topic queries equal the rebuilt index and name nothing
  mutation         AC7: broken designs are caught by every family of checks
  refresh          AC21: deleted documents vanish, added ones appear only for permitted roles
  injection_loop   AC12: the scripted injection is stopped, wrapped as data, not kept

The result goes to evals/results/leakage-<date>.json (EvalEnvelope, kind "leakage"). Nothing
random or machine-specific is written into it: the fresh canary token is not recorded. The exit
code is 1 when any case failed. The file is written either way, so a failing case is on record.
Run it through the heavy-command wrapper on a small machine: it needs about 3 GB of free memory.
The file must be run again after the corpus or the indexes are rebuilt.
"""

from __future__ import annotations

import argparse
import datetime
import gc
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT / "src", ROOT):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from citebase import config  # noqa: E402
from citebase.config import ROLES  # noqa: E402
from citebase.ingest.build import build_all  # noqa: E402
from citebase.models.evals import EvalEnvelope, LeakageReport  # noqa: E402
from corpus.generate import generate  # noqa: E402
from tests.integration.leakage_helpers import (  # noqa: E402
    CHECK_FAMILIES,
    MUTANTS,
    CheckResult,
    World,
    ac5_queries,
    access_error_on_unpatched,
    build_refresh_states,
    check_byte_scan,
    check_canaries,
    check_files_equal,
    check_flagged_wrapping,
    check_id_uniformity,
    check_injection,
    check_noninterference,
    check_state,
    check_title_topic,
    compare_with_global,
    fresh_token,
    get_world,
    run_injection_scenarios,
    run_mutant,
)

COMMAND = "python evals/run_leakage.py"
RESULTS_DIR = ROOT / "evals" / "results"
SUITES = (
    "noninterference",
    "canaries",
    "id_uniformity",
    "byte_scan",
    "title_topic",
    "mutation",
    "refresh",
    "injection_loop",
)


def _head_commit() -> str:
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip()


def suite_noninterference(world: World) -> CheckResult:
    result = CheckResult()
    for role in ROLES:
        result.extend(
            check_noninterference(
                role, world.baseline(role), world.rebuilt(role), world.info, ac5_queries(world.info)
            )
        )
        result.extend(check_files_equal(role, world.baseline_root, world.rebuilt_roots[role]))
    return result


def suite_per_role(world: World, name: str) -> CheckResult:
    result = CheckResult()
    token = fresh_token(world.info)
    for role in ROLES:
        index = world.baseline(role)
        if name == "canaries":
            result.extend(check_canaries(role, index, world.info, token))
        elif name == "id_uniformity":
            result.extend(check_id_uniformity(role, index, world.info))
        elif name == "byte_scan":
            result.extend(check_byte_scan(role, world.baseline_root / role, world.info))
        else:
            result.extend(
                check_title_topic(role, index, world.rebuilt(role), world.info, world.facts)
            )
    return result


def suite_mutation(world: World, work: Path, notes: list[str]) -> CheckResult:
    """Each case passes when the broken design is CAUGHT (the checks report violations)."""
    result = CheckResult()
    for role in ROLES:
        for mutant in MUTANTS:
            found = run_mutant(world, role, mutant, work / f"mutant-{role}-{mutant}")
            for family in CHECK_FAMILIES:
                caught = len(found[family].violations)
                result.case(caught > 0, f"{role}/{mutant}: {family} did not fail")
                notes.append(
                    f"  {role:<11} {mutant:<20} {family:<16} {caught} of {found[family].cases} cases fail"
                )
        result.extend(access_error_on_unpatched(world, role))
        queries = ac5_queries(world.info)
        for mode in ("bm25", "vector"):
            cmp = compare_with_global(world, role, mode, queries)
            result.case(cmp.invisible_hits == 0, f"{role}/{mode}: naive visibility check failed")
            result.case(
                cmp.queries_with_shared_difference >= 1,
                f"{role}/{mode}: global index with post-hoc filtering shows no score or rank difference",
            )
            notes.append(
                f"  {role:<11} global index, post-hoc filter, {mode:<6}: "
                f"{cmp.queries_with_shared_difference} of {cmp.queries_compared} queries differ in "
                f"score or rank on a shared passage; forbidden hits {cmp.invisible_hits}"
            )
    return result


def suite_refresh(world: World, work: Path) -> CheckResult:
    states = build_refresh_states(world.info, world.baseline_root, work / "refresh")
    result = CheckResult()
    for role in ROLES:
        result.extend(
            check_state(
                role,
                states.root_after_restricted_delete,
                states.baseline_root,
                states.info,
                [states.restricted_deleted],
                [],
            )
        )
        result.extend(
            check_state(
                role,
                states.root_after_visible_delete_and_add,
                states.baseline_root,
                states.info,
                [states.restricted_deleted, states.visible_deleted],
                states.new_docs,
            )
        )
    return result


def suite_injection(world: World) -> CheckResult:
    result = check_injection(run_injection_scenarios(world), world.info)
    result.extend(check_flagged_wrapping(world))
    return result


def run_suites(work: Path) -> tuple[dict[str, CheckResult], list[str]]:
    corpus = work / "corpus"
    facts = generate(corpus)
    index_root = work / "index"
    build_all(corpus, index_root)
    gc.collect()
    world = get_world(corpus, facts, index_root, work / "pruned")
    notes: list[str] = []
    results = {
        "noninterference": suite_noninterference(world),
        "canaries": suite_per_role(world, "canaries"),
        "id_uniformity": suite_per_role(world, "id_uniformity"),
        "byte_scan": suite_per_role(world, "byte_scan"),
        "title_topic": suite_per_role(world, "title_topic"),
        "mutation": suite_mutation(world, work, notes),
        "refresh": suite_refresh(world, work),
        "injection_loop": suite_injection(world),
    }
    return results, notes


def build_envelope(results: dict[str, CheckResult], today: str) -> EvalEnvelope:
    report = LeakageReport(
        suites={name: {"cases": r.cases, "passed": r.passed} for name, r in results.items()}
    )
    return EvalEnvelope(
        kind="leakage",
        date=today,
        commit=_head_commit(),
        config_hash=config.config_hash(),
        n=sum(r.cases for r in results.values()),
        command=COMMAND,
        payload=report.model_dump(),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the permission checks and write the result.")
    parser.add_argument("--out-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--date", default=datetime.date.today().isoformat())
    parser.add_argument("--no-write", action="store_true", help="print only")
    args = parser.parse_args(argv)

    with tempfile.TemporaryDirectory(prefix="citebase-leakage-") as tmp:
        results, notes = run_suites(Path(tmp))

    print("permission checks (same check functions as tests/integration)")
    for name in SUITES:
        r = results[name]
        print(f"  {name:<16} {r.passed:>6} of {r.cases:>6} cases passed")
    print("mutation detail (a case passes when the broken design is caught):")
    for line in notes:
        print(line)
    failed = False
    for name in SUITES:
        for violation in results[name].violations:
            failed = True
            print(f"  FAILED [{name}] {violation}")
    print("result: " + ("some cases failed" if failed else "all cases passed"))
    if not args.no_write:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        target = args.out_dir / f"leakage-{args.date}.json"
        envelope = build_envelope(results, args.date)
        target.write_text(envelope.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target.relative_to(ROOT) if target.is_relative_to(ROOT) else target}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
