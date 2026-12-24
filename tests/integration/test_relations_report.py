"""AC11, held-out half: `evals/run_relations.py --report` on the committed corpus.

The thresholds were fixed on three tuning pairs and four look-alikes (commit 6b1c71f) before the
held-out paragraphs existed (commit ba5b1a0). The committed result is what it is: the held-out
pairs are not found at those thresholds. These tests pin that result to the file, check the
parts that must hold (tuning pairs, no look-alike, supersession by rule), and show with a
looser threshold that the pairs are really there to be found, so the miss is a property of the
thresholds and not a matching bug.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from citebase import config
from citebase.index_store import read_role_index
from citebase.models.evals import EvalEnvelope, RelationsReport
from corpus.spec import HELDOUT_CONFLICT_DOCS
from evals import run_relations as rel

PINNED_HASH = "dfe7c0a4b146"


@pytest.fixture(scope="module")
def fresh() -> dict[str, object]:
    return rel.report(config.CORPUS_DIR)


def _committed() -> tuple[EvalEnvelope, RelationsReport]:
    path = sorted(config.RESULTS_DIR.glob("relations-2*.json"))[-1]
    env = EvalEnvelope.model_validate_json(path.read_text(encoding="utf-8"))
    return env, RelationsReport.model_validate(env.payload)


def test_the_thresholds_and_their_hash_are_unchanged() -> None:
    assert (config.CONFLICT_COSINE_MIN, config.CONFLICT_MIN_SHARED_TOPIC_TERMS) == (0.5, 1)
    assert config.relations_config_hash() == PINNED_HASH


def test_a_fresh_report_equals_the_committed_file(fresh: dict[str, object]) -> None:
    env, committed = _committed()
    assert env.kind == "relations" and env.command == "python evals/run_relations.py --report"
    for name in RelationsReport.model_fields:
        assert fresh[name] == getattr(committed, name), name


def test_tuning_pairs_found_no_lookalike_and_supersession_by_rule(
    fresh: dict[str, object],
) -> None:
    assert (fresh["tuning_pairs_found"], fresh["tuning_pairs_total"]) == (3, 3)
    assert fresh["lookalikes_flagged"] == []
    assert fresh["superseded_found"] == [
        "KB-004 superseded by KB-003 (declared)",
        "KB-015 superseded by KB-014 (rule)",
        "KB-019 superseded by KB-018 (declared)",
    ]


def test_heldout_pairs_are_four_and_the_committed_count_is_what_it_is(
    fresh: dict[str, object],
) -> None:
    assert fresh["heldout_pairs_total"] == len(HELDOUT_CONFLICT_DOCS) == 4
    assert fresh["heldout_pairs_found"] == 0  # reported as found by the thresholds, not tuned for
    diag = fresh["heldout_diagnostics"]
    assert isinstance(diag, dict) and len(diag) == 4
    for per_role in diag.values():
        for d in per_role.values():
            assert d["cosine"] < config.CONFLICT_COSINE_MIN  # the reason for each miss
            assert d["shared_topic_terms"] >= config.CONFLICT_MIN_SHARED_TOPIC_TERMS
            assert d["differing_values"]  # the two passages do state different values


def test_every_flagged_pair_is_in_the_committed_index_relations(fresh: dict[str, object]) -> None:
    """The report and the index build use the same detector: the flagged pairs are the stored ones."""
    stored = {
        (p.a_doc, p.b_doc)
        for role in config.ROLES
        for p in read_role_index(role).relations.conflicts
    }
    assert stored == {("KB-001", "KB-002"), ("KB-014", "KB-016"), ("KB-018", "KB-024")}
    assert fresh["flagged_other_pairs"] == []  # nothing flagged beyond the three planted pairs


def test_the_miss_is_the_threshold_not_the_matching(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Control: at a cosine floor below the measured values the same code finds all four held-out
    pairs (and flags other pairs too, which is why 0.5 was chosen). Nothing is written."""
    monkeypatch.setattr(config, "CONFLICT_COSINE_MIN", 0.15)
    loose = rel.report(config.CORPUS_DIR)
    assert loose["heldout_pairs_found"] == 4
    assert loose["config_hash"] != PINNED_HASH
    assert len(loose["flagged_other_pairs"]) > 0  # type: ignore[arg-type]


def test_write_report_writes_a_valid_envelope_and_nothing_else(
    fresh: dict[str, object], tmp_path: Path
) -> None:
    path = rel.write_report(fresh, "2099-01-01", tmp_path)
    assert path.name == "relations-2099-01-01.json" and [p.name for p in tmp_path.iterdir()] == [
        path.name
    ]
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["kind"] == "relations" and data["config_hash"] == PINNED_HASH
    RelationsReport.model_validate(data["payload"])
    assert "heldout_diagnostics" not in data["payload"]
    assert "precision" not in path.read_text(encoding="utf-8").lower()
