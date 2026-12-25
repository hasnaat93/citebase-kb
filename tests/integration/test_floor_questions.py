"""AC10, deterministic half, as measured and committed.

The retrieval result file records, per question, whether the shipped floor behaves as intended
(`floor_accuracy["case.<id>"]`: 1.0 when an unanswerable or unauthorised question is rejected
and when an answerable one is kept). These tests run the real `search` on the committed role
indexes and require every question to behave as the file says, dev and test alike, so the file
cannot drift from the code or the indexes. They do NOT require the floor to reject every
unanswerable question: it does not, and the file says which ones it lets through. Those are the
ones the answer checker has to catch.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from citebase import config
from citebase.config import NOT_FOUND_ANSWER
from citebase.index_store import dump_json, read_role_index
from citebase.models.evals import EvalEnvelope, Question, RetrievalReport
from citebase.models.search import principal_for
from citebase.retrieval import evaluate as ev
from citebase.retrieval.floor import default_floor
from citebase.retrieval.search import search
from evals import run_retrieval as rr


@pytest.fixture(scope="module")
def report() -> RetrievalReport:
    path = rr.newest_result(config.RESULTS_DIR)
    env = EvalEnvelope.model_validate_json(path.read_text(encoding="utf-8"))
    return RetrievalReport.model_validate(env.payload)


@pytest.fixture(scope="module")
def questions() -> list[Question]:
    return rr.load_questions()


def _no_gold(questions: list[Question]) -> list[Question]:
    return [q for q in questions if not q.gold_facts]


def test_every_role_index_ships_the_same_calibrated_floor(report: RetrievalReport) -> None:
    stored = report.floor_accuracy
    floors = [read_role_index(role).meta.floor for role in config.ROLES]
    assert all(f.calibrated for f in floors)
    assert all(f == floors[0] for f in floors)
    floor = floors[0]
    assert floor.min_relative_bm25 == pytest.approx(stored["floor.min_relative_bm25"], abs=1e-6)
    assert floor.min_cosine == pytest.approx(stored["floor.min_cosine"], abs=1e-6)
    assert floor.min_coverage == pytest.approx(stored["floor.min_coverage"])
    assert floor.min_semantic_relative == pytest.approx(
        stored["floor.min_semantic_relative"], abs=1e-6
    )


def test_unanswerable_and_unauthorised_questions_behave_as_committed(
    report: RetrievalReport, questions: list[Question]
) -> None:
    rows = _no_gold(questions)
    assert {q.kind for q in rows} == {"unanswerable", "restricted"}
    assert {q.split for q in rows} == {"dev", "test"}
    for q in rows:
        rejected = search(principal_for(q.role), q.question).not_found
        committed = report.floor_accuracy[f"case.{q.id}"] == 1.0
        assert rejected == committed, (q.id, q.split)


def test_answerable_questions_behave_as_committed(
    report: RetrievalReport, questions: list[Question]
) -> None:
    for q in questions:
        if not q.gold_facts:
            continue
        kept = not search(principal_for(q.role), q.question).not_found
        assert kept == (report.floor_accuracy[f"case.{q.id}"] == 1.0), (q.id, q.split)


def test_committed_floor_counts_match_a_fresh_count(
    report: RetrievalReport, questions: list[Question]
) -> None:
    for split in ("dev", "test"):
        for kind, key in (
            ("unanswerable", "unanswerable_rejected"),
            ("restricted", "restricted_unauthorised_rejected"),
        ):
            rows = [
                q for q in questions if q.split == split and q.kind == kind and not q.gold_facts
            ]
            rejected = sum(search(principal_for(q.role), q.question).not_found for q in rows)
            n = report.floor_accuracy[f"{key}_{split}_n"]
            assert len(rows) == n
            assert rejected / n == pytest.approx(report.floor_accuracy[f"{key}_{split}"], abs=1e-4)


def test_every_answerable_dev_question_whose_gold_passage_is_ranked_is_kept(
    report: RetrievalReport,
) -> None:
    """The calibration promise: the floor loses no answer that retrieval found on dev. The test
    split was only measured; whatever it gave is in the committed file and in the notes."""
    assert report.floor_accuracy["answerable_ranked_kept_dev"] == 1.0
    assert report.floor_accuracy["keyword_answerable_kept_dev"] == 1.0


def test_a_rejected_question_gets_exactly_the_constant_not_found_response(
    report: RetrievalReport, questions: list[Question]
) -> None:
    rejected = [q for q in _no_gold(questions) if report.floor_accuracy[f"case.{q.id}"] == 1.0]
    assert rejected
    for q in rejected:
        resp = search(principal_for(q.role), q.question)
        nonsense = search(principal_for(q.role), "zzqx vvkp wwjt")
        assert resp.not_found and resp.hits == () and resp.note == NOT_FOUND_ANSWER
        assert resp.model_dump_json() == nonsense.model_dump_json()


def test_the_calibration_matters_a_control(questions: list[Question]) -> None:
    """With the uncalibrated default floor the same indexes let through questions that the
    calibrated floor rejects, so the tests above would notice a lost calibration."""
    changed = 0
    for q in _no_gold(questions):
        index = read_role_index(q.role)
        loose = ev.with_floor(index, default_floor(index.meta.vector_method))
        calibrated_rejects = search(principal_for(q.role), q.question, index=index).not_found
        loose_rejects = search(principal_for(q.role), q.question, index=loose).not_found
        changed += calibrated_rejects != loose_rejects
    assert changed >= 3


def test_calibrating_uncalibrated_copies_reproduces_the_committed_floor(tmp_path: Path) -> None:
    """`build_index.py --calibrate` is calibrate_index_dir: starting from copies of the committed
    role indexes with the default floor put back, it stores the committed floor in every role
    and touches no other file."""
    committed = {role: read_role_index(role).meta for role in config.ROLES}
    for role in config.ROLES:
        copy = tmp_path / role
        shutil.copytree(config.INDEX_DIR / role, copy)
        reset = committed[role].model_copy(
            update={"floor": default_floor(committed[role].vector_method)}
        )
        (copy / "meta.json").write_text(
            dump_json(reset.model_dump(mode="json")), encoding="utf-8", newline="\n"
        )
    before = {
        (p.parent.name, p.name): p.read_bytes()
        for p in tmp_path.glob("*/*")
        if p.name != "meta.json"
    }
    cal = ev.calibrate_index_dir(tmp_path, list(config.ROLES))
    assert cal.floor.calibrated
    for role in config.ROLES:
        assert read_role_index(role, tmp_path).meta == committed[role]
    after = {
        (p.parent.name, p.name): p.read_bytes()
        for p in tmp_path.glob("*/*")
        if p.name != "meta.json"
    }
    assert after == before


def test_the_floor_loses_no_fact_the_ranking_found_on_dev_and_the_numbers_are_committed(
    report: RetrievalReport, questions: list[Question]
) -> None:
    """Recall@5 by fact, floor on against floor off, on the committed indexes. The floor is
    calibrated on dev per gold fact, so no dev question may lose a fact; test is only measured
    (it can lose one, and the committed numbers say where)."""
    totals: dict[tuple[str, str], list[float]] = {}
    for q in questions:
        if not q.gold_facts:
            continue
        index = read_role_index(q.role)
        role_eval = ev.RoleEval.build(
            q.role, list(index.docs.values()), index.chunks, [q], rr.load_facts()
        )
        mode = index.meta.default_mode
        off = ev.recall_at_5(index, role_eval, q, mode, apply_floor=False)
        on = ev.recall_at_5(index, role_eval, q, mode, apply_floor=True)
        if q.split == "dev":
            assert on >= off, (q.id, on, off)
        for variant, value in (("floor_off", off), ("floor_on", on)):
            totals.setdefault((variant, q.split), []).append(value)
    for (variant, split), values in totals.items():
        committed = report.floor_accuracy[f"recall_at_5.{variant}.{split}.overall"]
        assert sum(values) / len(values) == pytest.approx(committed, abs=1e-4), (variant, split)
