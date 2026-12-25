"""scripts/record_run.py: the guards, the ledger and the promotion of a kept attempt.

No model is called: the claude-code driver is replaced by a scripted driver, which the header
labels `scripted`. What is tested is the script's own behaviour: it refuses to record over
uncommitted source, it stops at three attempts and at the spending cap, it writes one ledger line
per attempt, and --promote refuses a file whose model text was edited.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from citebase import config
from citebase.agent.trace import load_trace
from tests.fixtures.traces.scripted import ScriptedDriver, calls_step, final_step, tool_call

ROOT = Path(__file__).resolve().parents[2]


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("record_run", ROOT / "scripts" / "record_run.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["record_run"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def script(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    module = load_script()
    abstain = {"sentences": [], "not_in_documents": True, "notes": config.NOT_FOUND_ANSWER}

    def driver(model: str) -> ScriptedDriver:
        return ScriptedDriver(
            [
                calls_step("search", tool_call("c1", "search_kb", query="alder valley contract")),
                final_step("done", abstain),
            ]
        )

    monkeypatch.setattr(module, "ClaudeCodeDriver", driver)
    monkeypatch.setattr(module, "git", lambda *a: "0123456789abcdef0123456789abcdef01234567")
    return module


def run_cli(script: ModuleType, *args: str) -> int:
    return int(script.main(list(args)))


def test_the_four_runs_are_defined_with_their_roles_and_prompts() -> None:
    runs = load_script().RUNS
    assert sorted(runs) == ["r1_conflict", "r2_insufficient", "r3_injection", "r4_rejected"]
    assert [runs[r].role for r in sorted(runs)] == ["support", "support", "engineer", "support"]
    assert runs["r4_rejected"].prompt_variant == "permissive"
    assert {runs[r].prompt_variant for r in ("r1_conflict", "r2_insufficient", "r3_injection")} == {
        "standard"
    }
    assert "Alder Valley Dairy" in runs["r2_insufficient"].question


def test_one_attempt_is_saved_and_one_ledger_line_is_written(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "dirty_source_files", lambda: [])
    monkeypatch.setattr(script, "dirty_index_files", lambda: [])
    code = run_cli(script, "--run", "r2_insufficient", "--attempts-dir", str(tmp_path))
    assert code == 0
    ledger = script.read_ledger(tmp_path)
    assert len(ledger) == 1
    row: dict[str, Any] = ledger[0]
    assert (row["run_id"], row["attempt"], row["saved"]) == ("r2_insufficient", 1, True)
    trace = load_trace(tmp_path / row["file"])
    assert trace.header.attempts_note.startswith("attempt 1 of 3")
    assert trace.header.commit == "0123456789abcdef0123456789abcdef01234567"
    assert trace.header.steps == 2 and row["steps"] == 2
    assert row["input_tokens"] == trace.header.usage.input_tokens > 0


def test_it_refuses_to_record_while_src_has_uncommitted_changes(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "dirty_source_files", lambda: [" M src/citebase/config.py"])
    monkeypatch.setattr(script, "dirty_index_files", lambda: [])
    code = run_cli(script, "--run", "r1_conflict", "--attempts-dir", str(tmp_path))
    assert code == 2 and script.read_ledger(tmp_path) == []


def test_it_refuses_a_fourth_attempt_and_a_spent_budget(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "dirty_source_files", lambda: [])
    monkeypatch.setattr(script, "dirty_index_files", lambda: [])
    lines = [
        {"run_id": "r1_conflict", "attempt": n, "cost_usd": 0.1, "saved": True} for n in (1, 2, 3)
    ]
    (tmp_path / "ledger.jsonl").write_text(
        "\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8"
    )
    assert run_cli(script, "--run", "r1_conflict", "--attempts-dir", str(tmp_path)) == 2
    assert len(script.read_ledger(tmp_path)) == 3
    # a different run is still allowed while the total is under the cap ...
    assert run_cli(script, "--run", "r2_insufficient", "--attempts-dir", str(tmp_path)) == 0
    # ... and not once the total has reached it
    with (tmp_path / "ledger.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"run_id": "r3_injection", "attempt": 1, "cost_usd": 2.0}) + "\n")
    assert run_cli(script, "--run", "r4_rejected", "--attempts-dir", str(tmp_path)) == 2


def test_promote_copies_a_verified_attempt_and_refuses_an_edited_one(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "dirty_source_files", lambda: [])
    monkeypatch.setattr(script, "dirty_index_files", lambda: [])
    run_cli(script, "--run", "r2_insufficient", "--attempts-dir", str(tmp_path))
    attempt = tmp_path / "r2_insufficient.attempt1.json"
    out = tmp_path / "traces"
    assert run_cli(script, "--promote", str(attempt), "--out-dir", str(out)) == 0
    assert load_trace(out / "r2_insufficient.json").header.run_id == "r2_insufficient"

    data = json.loads(attempt.read_text(encoding="utf-8"))
    data["steps"][0]["decision"]["note"] = "edited"
    attempt.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="trace was edited"):
        script.promote(attempt, tmp_path / "other")
    assert not (tmp_path / "other").exists()


def test_check_mode_makes_no_model_call(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    def no_process(*args: object, **kwargs: object) -> None:
        raise AssertionError("a process was started")

    module = load_script()
    monkeypatch.setattr(subprocess, "run", no_process)
    monkeypatch.setattr(subprocess, "Popen", no_process)
    assert module.main(["--check"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert [line.split(":")[0] for line in lines] == sorted(
        module.RUNS, key=list(module.RUNS).index
    )
    assert all("first search returns" in line for line in lines)
