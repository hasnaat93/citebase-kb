"""The quality report (plan 3.8) on the hand-made fixture index.

Every finding type is checked against a fixture where the answer is known, including the cases
that must stay empty (a role that cannot see a document must not be told about it).
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from citebase import quality
from citebase.config import Role
from citebase.index_store import clear_index_cache, write_role_index
from citebase.models.index import Relations, SupersedeLink
from tests.fixtures_index import fixture_role_index, passage_id_of

FACT_ALARM = "The reefer door-open alarm fires when a trailer door stays open for 10 minutes."
FACT_DAIRY = "Alder Valley Dairy must be notified within 2 hours of an excursion."


def _questions(path: Path, rows: list[dict[str, object]]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def _row(qid: str, question: str, gold: list[str], kind: str = "single") -> dict[str, object]:
    return {
        "id": qid,
        "role": "compliance",
        "question": question,
        "kind": kind,
        "gold_facts": gold,
        "expect": "answer",
        "split": "dev",
        "source": "author",
    }


@pytest.fixture
def folders(tmp_path: Path) -> dict[str, Path]:
    clear_index_cache()
    index_dir = tmp_path / "index"
    for role in ("support", "compliance"):
        write_role_index(fixture_role_index(role), index_dir / role)
    facts = tmp_path / "facts.json"
    facts.write_text(
        json.dumps(
            {
                "F-ALARM": {"id": "F-ALARM", "doc_id": "KB-001", "sentence": FACT_ALARM},
                "F-DAIRY": {"id": "F-DAIRY", "doc_id": "KB-029", "sentence": FACT_DAIRY},
            }
        ),
        encoding="utf-8",
    )
    questions = _questions(
        tmp_path / "questions.jsonl",
        [
            _row("q-found", "door open alarm minutes trailer", ["F-ALARM"]),
            _row("q-weak", "xyzzy plugh", ["F-DAIRY"]),
            _row("q-none", "anything at all", []),
        ],
    )
    return {"index": index_dir, "facts": facts, "questions": questions}


def report(role: Role, folders: dict[str, Path]) -> dict[str, Any]:
    return quality.quality_report(
        role,
        index_dir=folders["index"],
        questions_path=folders["questions"],
        facts_path=folders["facts"],
    )


def test_findings_on_the_compliance_index(folders: dict[str, Path]) -> None:
    r = report("compliance", folders)
    assert r["role"] == "compliance"
    (conflict,) = r["conflict_candidates"]
    assert conflict["docs"] == ["KB-001", "KB-002"]
    assert conflict["differing"] == [{"a": "10 minutes", "b": "7 minutes"}]
    assert conflict["owners"] == ["Support Operations", "Depot Operations"]
    assert conflict["versions"] == ["1.4", "2.0"]
    assert conflict["passages"] == [passage_id_of("KB-001", 0), passage_id_of("KB-002", 0)]
    assert [d["doc_id"] for d in r["outdated_documents"]] == ["KB-013"]
    assert [d["doc_id"] for d in r["missing_owner"]] == ["KB-010"]
    (link,) = r["superseded_still_linked"]
    assert (link["old_doc"], link["new_doc"], link["method"]) == ("KB-004", "KB-003", "declared")
    assert link["old_still_labelled_current"] is False
    assert r["undeclared_supersessions"] == []
    assert r["counts"] == {
        "conflict_candidates": 1,
        "outdated_documents": 1,
        "missing_owner": 1,
        "superseded_still_linked": 1,
        "undeclared_supersessions": 0,
        "weak_retrieval": 1,
    }


def test_weak_retrieval_lists_only_the_missed_question(folders: dict[str, Path]) -> None:
    weak = report("compliance", folders)["weak_retrieval"]
    assert weak["questions_checked"] == 2
    (miss,) = weak["weak"]
    assert miss["question_id"] == "q-weak"
    assert miss["missing_facts"] == ["F-DAIRY"]
    assert miss["missing_in_docs"] == ["KB-029"]
    assert miss["top_docs"] == []


def test_a_role_is_not_told_about_documents_it_cannot_see(folders: dict[str, Path]) -> None:
    r = report("support", folders)
    text = json.dumps(r)
    assert "KB-029" not in text and "KB-013" not in text and "KB-025" not in text
    assert r["outdated_documents"] == []
    weak = r["weak_retrieval"]
    assert weak["questions_not_answerable_by_this_role"] == 1
    assert weak["weak"] == []  # the dairy question is skipped, not "weak"


def test_a_rule_link_that_no_control_block_declares_is_listed(
    folders: dict[str, Path], tmp_path: Path
) -> None:
    clear_index_cache()
    index = fixture_role_index("compliance")
    docs = dict(index.docs)
    for doc_id in ("KB-003", "KB-004"):
        record = docs[doc_id]
        control = record.control.model_copy(update={"supersedes": (), "superseded_by": ()})
        docs[doc_id] = record.model_copy(update={"control": control})
    relations = Relations(
        superseded=(SupersedeLink(old_doc="KB-004", new_doc="KB-003", method="rule"),),
        config_hash="fixture",
    )
    changed = dataclasses.replace(index, docs=docs, relations=relations)
    write_role_index(changed, tmp_path / "other" / "compliance")
    r = quality.quality_report(
        "compliance",
        index_dir=tmp_path / "other",
        questions_path=folders["questions"],
        facts_path=folders["facts"],
    )
    (undeclared,) = r["undeclared_supersessions"]
    assert (undeclared["old_doc"], undeclared["new_doc"]) == ("KB-004", "KB-003")
    assert undeclared["versions"] == ["2.0", "3.0"]
    assert r["conflict_candidates"] == []


def test_markdown_has_one_section_per_finding_type(folders: dict[str, Path]) -> None:
    text = quality.render_markdown(report("compliance", folders))
    for heading in (
        "## Conflict candidates (1)",
        "## Outdated documents (1)",
        "## Documents with no owner (1)",
        "## Superseded documents still linked (1)",
        "## Undeclared supersessions found by rule (0)",
        "## Questions with weak retrieval",
        "## Limits",
    ):
        assert heading in text
    assert "KB-010" in text and "q-weak" in text


def test_cli_prints_json_and_refuses_to_write_into_the_repo(
    folders: dict[str, Path], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    quality.main(["--role", "compliance", "--index-dir", str(folders["index"]), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["role"] == "compliance" and "counts" in data

    target = tmp_path / "scratch" / "review.md"
    quality.main(
        [
            "--role",
            "compliance",
            "--index-dir",
            str(folders["index"]),
            "--markdown",
            "--out",
            str(target),
        ]
    )
    assert target.read_text(encoding="utf-8").startswith("# Knowledge-base review")

    for forbidden in ("corpus/out/review.md", "data/index/review.md", "traces/review.json"):
        with pytest.raises(SystemExit) as stop:
            quality.main(
                [
                    "--role",
                    "compliance",
                    "--index-dir",
                    str(folders["index"]),
                    "--out",
                    str(quality.ROOT / forbidden),
                ]
            )
        assert "refusing" in str(stop.value)
        assert not (quality.ROOT / forbidden).exists()


def test_the_module_never_opens_a_file_for_writing_without_out(
    folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    real_open: Any = Path.open

    def guard_open(self: Path, mode: str = "r", *a: Any, **k: Any) -> Any:
        assert not set(mode) & set("wax+"), f"write attempt: {self}"
        return real_open(self, mode, *a, **k)

    def guard_write(self: Path, *a: object, **k: object) -> int:
        raise AssertionError(f"write attempt: {self}")

    monkeypatch.setattr(Path, "open", guard_open)
    monkeypatch.setattr(Path, "write_text", guard_write)
    report("compliance", folders)
