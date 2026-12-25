"""Run the answer checker over the mutation set and write the result file (AC9).

    python evals/run_checker_mutations.py

Reads evals/checker_mutations.jsonl: invented sentences, good and altered, each with its passage
text inline. Every row goes through the real `check_answer`. Targets (AC9): no good sentence
dropped, and at least 95 percent of the alterations of the DESIGNED kinds dropped. The WEAK kinds
(negation, an appended clause, a swapped noun, a wrong subject) change the meaning with few or no
new words: the checker is lexical, not an entailment test, so these are reported class by class
and have no target; some of them are kept. The result goes to
evals/results/checker-mutations-<date>.json and the exit code is 1 when a target is missed (the
file is written either way).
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
MIN_DESIGNED_RATE = 0.95
# Alteration kinds the checker is built to catch (a number, a unit, a quote, a citation, a source).
DESIGNED_KINDS = frozenset(
    {
        "changed_number",
        "changed_unit",
        "word_number",
        "invented_quote",
        "wrong_passage_id",
        "dropped_quote_word",
        "low_overlap_paraphrase",
        "superseded_source",
    }
)
# Alteration kinds that keep most of the sentence's words: reported, no target.
WEAK_KINDS = frozenset({"negation", "appended_clause", "swapped_noun", "wrong_subject"})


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
        unknown = row.kind not in DESIGNED_KINDS | WEAK_KINDS | {"none"}
        if unknown:
            raise ValueError(f"{row.id}: alteration kind {row.kind!r} is in neither group")
    good = [r for r in rows if r.label == "good"]
    altered = [r for r in rows if r.label == "altered"]
    negations = [r for r in altered if r.kind == "negation"]
    others = [r for r in altered if r.kind != "negation"]
    designed = [r for r in altered if r.kind in DESIGNED_KINDS]
    weak = [r for r in altered if r.kind in WEAK_KINDS]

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
        by_kind={
            kind: {"total": counts["total"], "dropped": counts["dropped"]}
            for kind, counts in sorted(by_kind.items())
            if kind != "none"
        },
        designed_total=len(designed),
        designed_dropped=count_dropped(designed),
        weak_total=len(weak),
        weak_dropped=count_dropped(weak),
        failures=failures,
    )
    return report, by_kind


def targets_met(report: MutationReport) -> bool:
    rate = report.designed_dropped / report.designed_total
    return report.good_dropped == 0 and rate >= MIN_DESIGNED_RATE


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
    rate = report.designed_dropped / report.designed_total
    print(f"checker mutation set: n={n} ({report.good_total} good, {report.altered_total} altered)")
    print(
        f"good sentences dropped:           {report.good_dropped} of {report.good_total}  (target 0)"
    )
    print(
        f"designed alterations dropped:     {report.designed_dropped} of "
        f"{report.designed_total} = {rate:.1%}  (target at least {MIN_DESIGNED_RATE:.0%})"
    )
    print(
        f"weak-class alterations dropped:   {report.weak_dropped} of "
        f"{report.weak_total}  (no target; the check is lexical, see the classes below)"
    )
    for group, kinds in (("designed", DESIGNED_KINDS), ("weak", WEAK_KINDS)):
        for kind in sorted(kinds & set(by_kind)):
            counts = by_kind[kind]
            print(f"  {group:<8} {kind:<24} dropped {counts['dropped']} of {counts['total']}")
    for failure in report.failures:
        print(f"  kept: {failure}")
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
