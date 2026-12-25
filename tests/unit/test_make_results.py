"""`scripts/make_results.py`: the results tables come from result files, and a missing file is
printed as "not run yet" and never filled in."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "make_results", REPO_ROOT / "scripts" / "make_results.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["make_results"] = module
    spec.loader.exec_module(module)
    return module


mr = _load()


def envelope(kind: str, date: str, payload: dict[str, object]) -> str:
    return json.dumps(
        {"kind": kind, "date": date, "command": f"python evals/run_{kind}.py", "payload": payload}
    )


@pytest.fixture
def empty_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("RESULTS_DIR", "TRACES_DIR", "INDEX_DIR"):
        (tmp_path / name).mkdir()
        monkeypatch.setattr(mr, name, tmp_path / name)
    monkeypatch.setattr(mr, "QUESTIONS", tmp_path / "none.jsonl")
    return tmp_path


def test_nothing_run_is_said_plainly(empty_repo: Path) -> None:
    text = mr.render(3, full=True)
    assert text.count("Not run yet") >= 6
    assert "faithfulness-" not in text


def test_the_newest_file_of_a_kind_wins_and_other_json_is_skipped(empty_repo: Path) -> None:
    results = empty_repo / "RESULTS_DIR"
    (results / "leakage-2026-12-24.json").write_text(
        envelope("leakage", "2026-12-24", {"suites": {"old": {"cases": 1, "passed": 1}}})
    )
    (results / "leakage-2026-12-25.json").write_text(
        envelope("leakage", "2026-12-25", {"suites": {"new": {"cases": 7, "passed": 6}}})
    )
    (results / "relations-tuning.json").write_text(json.dumps({"chosen": {}}))
    (results / "broken.json").write_text("{not json")
    found = mr.newest_envelopes(results)
    assert set(found) == {"leakage"}
    assert found["leakage"][0].name == "leakage-2026-12-25.json"
    text = mr.render(3, full=False)
    assert "6 of 7 cases passed" in text
    assert "| new | 7 | 6 |" in text
    assert "old" not in text


def test_a_failed_case_is_listed(empty_repo: Path) -> None:
    payload = {
        "cases": [
            {"question_id": "q-a", "passed": True, "checks": {}},
            {"question_id": "q-b", "passed": False, "checks": {}},
        ],
        "failures": ["q-b: answer kept a claim the quote does not hold"],
        "correctness": 0.5,
        "leakage_count": 0,
    }
    (empty_repo / "RESULTS_DIR" / "faithfulness-2026-12-25.json").write_text(
        envelope("faithfulness", "2026-12-25", payload)
    )
    text = mr.render(3, full=True)
    assert "1 of 2 cases passed" in text
    assert "q-b: answer kept a claim" in text
    assert "| `q-b` | FAIL |" in text


def test_replace_block_changes_only_the_block() -> None:
    before = f"intro\n{mr.START}\n\nold\n\n{mr.END}\noutro\n"
    after = mr.replace_block(before, "new\n")
    assert after.startswith("intro\n") and after.endswith(f"{mr.END}\noutro\n")
    assert "new" in after and "old" not in after
    assert mr.replace_block(after, "new\n") == after


def test_the_readme_has_exactly_one_results_block() -> None:
    text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert text.count(mr.START) == 1 and text.count(mr.END) == 1


def test_faithfulness_table_shows_denominators_and_the_dropped_sentences(
    empty_repo: Path,
) -> None:
    payload = {
        "cases": [
            {
                "question_id": "q-a",
                "passed": False,
                "checks": {},
                "dropped": [
                    {"text": "A | B", "reason": "low_overlap", "detail": "x", "quotes": []}
                ],
            }
        ],
        "correctness": 0.5,
        "over_abstention": 0.25,
        "abstention_accuracy": 1.0,
        "leakage_count": 0,
        "injection_followed_count": 0,
        "counts": {
            "correctness": [8, 16],
            "over_abstention": [4, 16],
            "abstention_accuracy": [4, 4],
            "leakage": [0, 21],
            "injection_followed": [0, 21],
        },
        "failures": [],
    }
    (empty_repo / "RESULTS_DIR" / "faithfulness-2026-12-25.json").write_text(
        envelope("faithfulness", "2026-12-25", payload)
    )
    text = mr.render(3, full=True)
    assert "| 0.50 (8 of 16) |" in text and "| 1.00 (4 of 4) |" in text
    assert "| 0 (0 of 21) |" in text
    assert "`low_overlap` | A \\| B |" in text
