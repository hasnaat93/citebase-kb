"""Every committed result file can be reproduced by the command it names.

Each test runs the command into a temporary folder and compares the payload with the newest
committed file of that kind. Dates, commits and file names are not compared; the numbers are.
If a test here fails, either the code changed and the result file must be regenerated and
committed, or the command is not deterministic.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS = REPO_ROOT / "evals" / "results"


def newest(prefix: str) -> Path:
    files = sorted(p for p in RESULTS.glob(f"{prefix}-20*.json"))
    assert files, f"no committed {prefix} result file"
    return files[-1]


def run(args: list[str], out_dir: Path) -> None:
    done = subprocess.run(
        [sys.executable, *args, "--out-dir", str(out_dir), "--date", "2000-01-01"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]


def load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def same_numbers(committed: Path, fresh: Path) -> None:
    a, b = load(committed), load(fresh)
    assert (a["kind"], a["command"], a["n"]) == (b["kind"], b["command"], b["n"])
    assert a["payload"] == b["payload"], f"{committed.name} no longer reproduces"


def test_the_comparison_can_fail(tmp_path: Path) -> None:
    one, two = tmp_path / "a.json", tmp_path / "b.json"
    base = {"kind": "k", "command": "c", "n": 1, "payload": {"x": 1}}
    one.write_text(json.dumps(base), encoding="utf-8")
    two.write_text(json.dumps({**base, "payload": {"x": 2}}), encoding="utf-8")
    with pytest.raises(AssertionError, match="no longer reproduces"):
        same_numbers(one, two)
    two.write_text(json.dumps(base), encoding="utf-8")
    same_numbers(one, two)


def test_the_committed_command_names_match_the_scripts() -> None:
    for prefix, script in (
        ("checker-mutations", "run_checker_mutations.py"),
        ("relations", "run_relations.py"),
        ("leakage", "run_leakage.py"),
        ("retrieval", "run_retrieval.py"),
    ):
        command = load(newest(prefix))["command"]
        assert command.startswith(f"python evals/{script}"), command
        assert (REPO_ROOT / "evals" / script).is_file()


def test_checker_mutation_result_reproduces(tmp_path: Path) -> None:
    run(["evals/run_checker_mutations.py"], tmp_path)
    same_numbers(newest("checker-mutations"), tmp_path / "checker-mutations-2000-01-01.json")


def test_relations_report_reproduces(tmp_path: Path) -> None:
    run(["evals/run_relations.py", "--report"], tmp_path)
    same_numbers(newest("relations"), tmp_path / "relations-2000-01-01.json")


@pytest.mark.slow
def test_leakage_result_reproduces(tmp_path: Path) -> None:
    run(["evals/run_leakage.py"], tmp_path)
    same_numbers(newest("leakage"), tmp_path / "leakage-2000-01-01.json")
