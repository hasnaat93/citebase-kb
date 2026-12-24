"""AC4: the committed retrieval numbers can be reproduced, and the check can fail.

`evals/run_retrieval.py --fast` measures the overall dev recall@5 (by fact) of the committed
data/index in its own default mode and compares it with `dev_recall_at_5_chosen` of the newest
evals/results/retrieval-<date>.json. CI fails on a difference above 0.005. The full bake-off is
not rerun here (it takes about two minutes and the hosted index is what matters); the file's own
numbers are checked for consistency instead.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from citebase import config
from citebase.index_store import read_role_index
from citebase.models.evals import EvalEnvelope, RetrievalReport
from citebase.retrieval import evaluate as ev
from evals import run_retrieval as rr

RESULTS = config.RESULTS_DIR


def _committed() -> tuple[EvalEnvelope, RetrievalReport, Path]:
    path = rr.newest_result(RESULTS)
    env = EvalEnvelope.model_validate_json(path.read_text(encoding="utf-8"))
    return env, RetrievalReport.model_validate(env.payload), path


def test_the_result_file_is_a_valid_retrieval_envelope() -> None:
    env, report, path = _committed()
    assert env.kind == "retrieval" and env.date in path.name
    assert env.command == "python evals/run_retrieval.py"
    assert report.methods == list(ev.METHODS)
    assert set(report.results["bm25"]) == {"dev", "test"}
    for split in ("dev", "test"):
        for method in report.methods:
            overall = report.results[method][split]["overall"]
            assert overall.recall_at_5.n == overall.mrr.n > 0
            lo, hi = overall.recall_at_5.lo, overall.recall_at_5.hi
            assert lo <= overall.recall_at_5.value <= hi
    assert report.stale_hit_rate == 0.0


def test_committed_dev_recall_is_the_chosen_methods_overall_dev_cell() -> None:
    _, report, _ = _committed()
    name = report.chosen_method.partition("@")[0]
    cell = report.results[name]["dev"]["overall"].recall_at_5
    assert report.dev_recall_at_5_chosen == pytest.approx(cell.value, abs=1e-4)


def test_committed_choice_is_what_config_and_the_indexes_ship() -> None:
    _, report, _ = _committed()
    name, dims = rr.parse_label(report.chosen_method)
    spec = ev.spec_for(name, dims)
    assert config.DEFAULT_MODE == spec.mode
    if spec.vector == "lsa":
        assert (config.VECTOR_METHOD, config.LSA_DIMS) == ("lsa", dims)
    for role in config.ROLES:
        meta = read_role_index(role).meta
        assert meta.default_mode == config.DEFAULT_MODE
        assert meta.vector_method == config.VECTOR_METHOD
        assert meta.config_hash == config.config_hash()


def test_the_decision_rule_reproduces_the_committed_choice_from_the_committed_cells() -> None:
    _, report, _ = _committed()
    dev_overall = {m: report.results[m]["dev"]["overall"].recall_at_5.value for m in report.methods}
    dev_para = {m: report.results[m]["dev"]["paraphrase"].recall_at_5.value for m in report.methods}
    chosen, _ = ev.choose_method(dev_overall, dev_para)
    assert chosen == report.chosen_method.partition("@")[0]


def test_fast_check_agrees_with_the_committed_number() -> None:
    committed, label, _ = rr.committed_dev_recall(RESULTS)
    measured = rr.measure_shipped_dev_recall()
    assert abs(measured - committed) <= rr.FAST_TOLERANCE, (label, measured, committed)
    assert rr.main(["--fast"]) == 0


def test_the_fast_check_fails_when_the_committed_number_is_wrong(tmp_path: Path) -> None:
    """A control: a result file claiming a different dev recall makes the check fail."""
    _, _, path = _committed()
    data = json.loads(path.read_text(encoding="utf-8"))
    data["payload"]["dev_recall_at_5_chosen"] = round(
        data["payload"]["dev_recall_at_5_chosen"] + 0.02, 4
    )
    folder = tmp_path / "results"
    folder.mkdir()
    (folder / path.name).write_text(json.dumps(data), encoding="utf-8")
    assert rr.main(["--fast", "--results-dir", str(folder)]) == 1
    # and an unchanged copy passes
    shutil.copy(path, folder / path.name)
    assert rr.main(["--fast", "--results-dir", str(folder)]) == 0


def test_the_measurement_depends_on_the_ranking() -> None:
    """A control: the same questions scored in the vector mode of the same index give another
    number, so the fast check is measuring ranking and not a constant."""
    questions = [q for q in rr.load_questions() if q.split == "dev"]
    facts = rr.load_facts()
    index = read_role_index("support")
    role_eval = ev.RoleEval.build(
        "support", list(index.docs.values()), index.chunks, questions, facts
    )
    bm25 = ev.evaluate_questions(index, role_eval, questions, ev.spec_for("bm25"))
    vector = ev.evaluate_questions(index, role_eval, questions, ev.spec_for("ngram"))
    assert {k: v.ranked for k, v in bm25.items()} != {k: v.ranked for k, v in vector.items()}
