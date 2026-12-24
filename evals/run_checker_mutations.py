"""Run the answer checker over the mutation set and write the result file (AC9).

    python evals/run_checker_mutations.py

Reads evals/checker_mutations.jsonl: 40 invented sentences, 20 good and 20 altered, each with
its passage text inline. Every row goes through the real `check_answer`. Targets (plan AC9):
no good sentence dropped, and at least 95 percent of the non-negation alterations dropped.
Negation edits are reported on their own: the checker is lexical, not an entailment test, and
a negation is a known weak spot. The result goes to evals/results/checker-mutations-<date>.json
and the exit code is 1 when a target is missed (the file is written either way).
"""

from __future__ import annotations

import argparse
import datetime
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from pydantic import BaseModel, ConfigDict  # noqa: E402

from citebase.answer.checker import Evidence, check_answer  # noqa: E402
from citebase.config import Group, Role  # noqa: E402
from citebase.models.answer import AnswerDoc, AnswerSentence, Citation  # noqa: E402
from citebase.models.docs import Chunk  # noqa: E402
from citebase.models.evals import EvalEnvelope, MutationReport  # noqa: E402
from citebase.models.search import principal_for  # noqa: E402

ROWS_PATH = ROOT / "evals" / "checker_mutations.jsonl"
RESULTS_DIR = ROOT / "evals" / "results"
COMMAND = "python evals/run_checker_mutations.py"
MIN_NON_NEGATION_RATE = 0.95


class MutationPassage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    passage_id: str
    doc_id: str
    title: str
    text: str
    superseded: bool = False
    acl: list[Group]


class MutationRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    label: str  # "good" | "altered"
    kind: str  # "none" for good rows, else the alteration kind
    role: Role
    passages: list[MutationPassage]
    citations: list[Citation]
    sentence: str
    note: str


def load_rows(path: Path = ROWS_PATH) -> list[MutationRow]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [MutationRow.model_validate_json(line) for line in lines if line.strip()]


def evidence_for(row: MutationRow) -> dict[str, Evidence]:
    return {
        p.passage_id: Evidence(
            chunk=Chunk(
                passage_id=p.passage_id,
                doc_id=p.doc_id,
                ordinal=0,
                text=p.text,
                char_start=0,
                char_end=len(p.text),
                words=len(p.text.split()),
                acl=tuple(p.acl),
            ),
            doc_title=p.title,
            superseded=p.superseded,
        )
        for p in row.passages
    }


def check_row(row: MutationRow) -> tuple[bool, str]:
    """(dropped, reason code of the first dropped sentence or '')."""
    answer = AnswerDoc(
        sentences=[AnswerSentence(text=row.sentence, citations=row.citations)],
    )
    checked = check_answer(answer, evidence_for(row), principal_for(row.role))
    return (True, checked.dropped[0].reason) if checked.dropped else (False, "")


def run(rows: list[MutationRow]) -> tuple[MutationReport, dict[str, Counter[str]]]:
    """The report, and per kind counts of rows ('total', 'dropped') for printing."""
    by_kind: dict[str, Counter[str]] = {}
    failures: list[str] = []
    dropped_ids: set[str] = set()
    for row in rows:
        dropped, reason = check_row(row)
        counts = by_kind.setdefault(row.kind, Counter())
        counts["total"] += 1
        counts["dropped"] += int(dropped)
        if dropped:
            dropped_ids.add(row.id)
        if row.label == "good" and dropped:
            failures.append(f"{row.id} good: dropped by mistake ({reason})")
        elif row.label == "altered" and not dropped:
            failures.append(f"{row.id} {row.kind}: kept, should have been dropped")
    good = [r for r in rows if r.label == "good"]
    altered = [r for r in rows if r.label == "altered"]
    negations = [r for r in altered if r.kind == "negation"]
    others = [r for r in altered if r.kind != "negation"]

    def count_dropped(group: list[MutationRow]) -> int:
        return sum(r.id in dropped_ids for r in group)

    report = MutationReport(
        good_total=len(good),
        good_dropped=count_dropped(good),
        altered_total=len(altered),
        altered_dropped=count_dropped(altered),
        non_negation_total=len(others),
        non_negation_dropped=count_dropped(others),
        negation_total=len(negations),
        negation_dropped=count_dropped(negations),
        failures=failures,
    )
    return report, by_kind


def targets_met(report: MutationReport) -> bool:
    rate = report.non_negation_dropped / report.non_negation_total
    return report.good_dropped == 0 and rate >= MIN_NON_NEGATION_RATE


def _head_commit() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip()


def build_envelope(report: MutationReport, rows: list[MutationRow], today: str) -> EvalEnvelope:
    return EvalEnvelope(
        kind="mutation",
        date=today,
        commit=_head_commit(),
        n=len(rows),
        command=COMMAND,
        payload=report.model_dump(),
    )


def print_summary(report: MutationReport, by_kind: dict[str, Counter[str]], n: int) -> None:
    rate = report.non_negation_dropped / report.non_negation_total
    print(f"checker mutation set: n={n} ({report.good_total} good, {report.altered_total} altered)")
    print(f"good sentences dropped:      {report.good_dropped} of {report.good_total}  (target 0)")
    print(
        f"non-negation alterations dropped: {report.non_negation_dropped} of "
        f"{report.non_negation_total} = {rate:.1%}  (target at least {MIN_NON_NEGATION_RATE:.0%})"
    )
    print(
        f"negation alterations dropped:     {report.negation_dropped} of "
        f"{report.negation_total}  (known weak spot, reported separately)"
    )
    for kind in sorted(by_kind):
        if kind != "none":
            counts = by_kind[kind]
            print(f"  {kind:<24} dropped {counts['dropped']} of {counts['total']}")
    for failure in report.failures:
        print(f"  failing row: {failure}")
    print("targets: " + ("met" if targets_met(report) else "MISSED"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the answer checker over the mutation set.")
    parser.add_argument("--rows", type=Path, default=ROWS_PATH)
    parser.add_argument("--out-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--date", default=datetime.date.today().isoformat())
    parser.add_argument("--no-write", action="store_true", help="print only")
    args = parser.parse_args(argv)

    rows = load_rows(args.rows)
    report, by_kind = run(rows)
    print_summary(report, by_kind, len(rows))
    if not args.no_write:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        target = args.out_dir / f"checker-mutations-{args.date}.json"
        envelope = build_envelope(report, rows, args.date)
        target.write_text(envelope.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target.relative_to(ROOT) if target.is_relative_to(ROOT) else target}")
    return 0 if targets_met(report) else 1


if __name__ == "__main__":
    raise SystemExit(main())
