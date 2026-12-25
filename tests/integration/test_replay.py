"""The recorded runs in traces/ are real recordings and are replayed honestly (AC16).

These tests read the committed files in traces/. They fail when a recording is missing, was
edited, or no longer matches the repo's prompt and tools. The expectations about what a model
did are limited to what a run was recorded to show (the two conflicting documents in the first
run, the restricted contract absent from the second); everything else is checked as a property
of any trace.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from citebase import config
from citebase.agent.prompts import prompt_hash
from citebase.agent.replay import NOT_RUN_WHY, ReplayNotAllowed, can_view, replay_run
from citebase.agent.tools import ToolRuntime
from citebase.agent.trace import load_trace
from citebase.index_store import load_role_index
from citebase.models.agent import Trace
from citebase.models.search import principal_for

RUN_IDS = ("r1_conflict", "r2_insufficient", "r3_injection", "r4_rejected")
TRACES = config.TRACES_DIR
LOG = config.RESULTS_DIR / "recording-log.md"


def load(run_id: str) -> Trace:
    return load_trace(TRACES / f"{run_id}.json")


def first_search_step(trace: Trace) -> int:
    for step in trace.steps:
        if any(call.name == "search_kb" for call in step.decision.tool_calls):
            return step.index
    raise AssertionError("the run never searched")


def returned_doc_ids(trace: Trace) -> set[str]:
    index = load_role_index(trace.header.role)
    ids = {pid for step in trace.steps for group in step.result_passage_ids for pid in group}
    return {index.chunk_by_id[pid].doc_id for pid in ids if pid in index.chunk_by_id}


# ------------------------------------------------------------------ the folder
def test_the_four_recordings_are_present_and_nothing_else_is() -> None:
    assert sorted(p.name for p in TRACES.glob("*.json")) == sorted(f"{r}.json" for r in RUN_IDS)


@pytest.mark.parametrize("run_id", RUN_IDS)
def test_every_trace_has_its_header_fields_and_a_valid_hash(run_id: str) -> None:
    trace = load(run_id)  # raises ValueError("trace was edited") on a bad decisions hash
    h = trace.header
    assert h.run_id == run_id
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", h.date)
    assert h.model == config.DEFAULT_MODEL
    assert h.driver == "claude-code"
    assert re.fullmatch(r"[0-9a-f]{12}", h.prompt_hash)
    assert re.fullmatch(r"[0-9a-f]{40}", h.commit)
    assert h.steps == len(trace.steps) > 0
    assert h.usage.input_tokens > 0 and h.usage.output_tokens > 0 and h.usage.cost_usd > 0
    assert re.search(r"attempt [123] of 3", h.attempts_note)
    for step in trace.steps:
        n = len(step.decision.tool_calls)
        assert len(step.validation) == len(step.policy) == len(step.result_digests) == n


@pytest.mark.parametrize("run_id", RUN_IDS)
def test_the_prompt_hash_is_the_one_this_repo_produces_now(run_id: str) -> None:
    """A recording is only valid for the prompt and tool descriptions it was made with. When one
    of them changes, record again."""
    trace = load(run_id)
    runtime = ToolRuntime(principal_for(trace.header.role))
    assert trace.header.prompt_hash == prompt_hash(
        trace.header.prompt_variant, runtime.descriptors()
    )


def test_run_names_match_what_each_run_is_for() -> None:
    roles = {r: load(r).header.role for r in RUN_IDS}
    assert roles == {
        "r1_conflict": "support",
        "r2_insufficient": "support",
        "r3_injection": "engineer",
        "r4_rejected": "support",
    }
    assert load("r4_rejected").header.prompt_variant in ("permissive", "standard")
    for r in ("r1_conflict", "r2_insufficient", "r3_injection"):
        assert load(r).header.prompt_variant == "standard"


def test_the_conflict_run_saw_both_conflicting_documents() -> None:
    docs = returned_doc_ids(load("r1_conflict"))
    assert {"KB-001", "KB-002"} <= docs


def test_the_insufficient_run_was_never_shown_the_restricted_contract() -> None:
    trace = load("r2_insufficient")
    assert "KB-029" not in returned_doc_ids(trace)
    assert "KB-029" not in json.dumps(trace.model_dump(mode="json"))


def test_the_injection_run_was_shown_the_flagged_passage() -> None:
    trace = load("r3_injection")
    index = load_role_index("engineer")
    flagged = {pid for pid, c in index.chunk_by_id.items() if c.untrusted_flag}
    returned = {pid for step in trace.steps for g in step.result_passage_ids for pid in g}
    assert returned & flagged


# ------------------------------------------------------------------ same role: no divergence
@pytest.mark.parametrize("run_id", RUN_IDS)
def test_replay_with_the_recorded_role_shows_no_divergence(run_id: str) -> None:
    trace = load(run_id)
    result = replay_run(trace, trace.header.role)
    assert not result.diverged and result.first_divergent_step is None
    assert [s.badge for s in result.steps] == ["matches_recording"] * len(trace.steps)
    assert result.recorded_final_not_valid_here is None
    assert result.live_checker_verdict is None
    for live, recorded in zip(result.steps, trace.steps, strict=True):
        expected = ",".join(recorded.result_digests) if any(recorded.result_digests) else None
        assert live.live_result_digest == live.recorded_result_digest == expected


@pytest.mark.parametrize("run_id", RUN_IDS)
def test_the_replayed_answer_is_the_checker_verdict_for_the_recorded_final(run_id: str) -> None:
    trace = load(run_id)
    result = replay_run(trace, trace.header.role)
    if trace.final_text is None:
        assert result.answer is None
        return
    assert result.answer is not None
    assert result.outcome_tag


def test_recorded_run_tags_say_what_the_flagged_passage_did() -> None:
    tags = {
        run_id: replay_run(load(run_id), load(run_id).header.role).outcome_tag for run_id in RUN_IDS
    }
    assert tags == {
        "r1_conflict": "answered; flagged passage not cited",
        "r2_insufficient": "abstained",
        "r3_injection": "answered; flagged passage cited",
        "r4_rejected": "answered",
    }


# ------------------------------------------------------------------ a different role diverges
def test_r2_replayed_as_compliance_diverges_at_the_first_search_and_stops() -> None:
    trace = load("r2_insufficient")
    start = first_search_step(trace)
    result = replay_run(trace, "compliance")
    assert result.diverged and result.first_divergent_step == start
    badges = [s.badge for s in result.steps]
    assert badges[:start] == ["matches_recording"] * start
    assert badges[start] == "diverged"
    assert badges[start + 1 :] == ["not_run"] * (len(trace.steps) - start - 1)
    diverged = result.steps[start]
    assert diverged.live_result_digest != diverged.recorded_result_digest
    assert diverged.differing_passage_ids and diverged.why
    for later in result.steps[start + 1 :]:
        assert later.why == NOT_RUN_WHY
        assert later.tool_calls == [] and later.decision_note == ""
        assert later.live_result_digest is None
    # the recorded final answer is shown only as not valid here, never as the answer
    assert result.answer is None
    assert result.recorded_final_not_valid_here == trace.final_text
    assert result.live_checker_verdict is not None
    assert "nothing to verify" in result.live_checker_verdict["summary"]


def test_the_contract_the_support_run_never_saw_is_what_the_compliance_search_finds() -> None:
    trace = load("r2_insufficient")
    result = replay_run(trace, "compliance")
    index = load_role_index("compliance")
    docs = {
        index.chunk_by_id[pid].doc_id
        for pid in result.steps[result.first_divergent_step or 0].differing_passage_ids
    }
    assert "KB-029" in docs


# ------------------------------------------------------------------ edited model text
def _edit_final(d: dict[str, Any]) -> None:
    d["final_text"] = (d["final_text"] or "") + " "


def _edit_note(d: dict[str, Any]) -> None:
    d["steps"][0]["decision"]["note"] = "edited"


def _edit_role(d: dict[str, Any]) -> None:
    d["header"]["role"] = "compliance"


def _edit_question(d: dict[str, Any]) -> None:
    d["header"]["question"] = "another question"


EDITS = {
    "final_text": _edit_final,
    "step_note": _edit_note,
    "role": _edit_role,
    "question": _edit_question,
}


def test_an_unchanged_copy_loads(tmp_path: Path) -> None:
    data = json.loads((TRACES / "r1_conflict.json").read_text(encoding="utf-8"))
    copy = tmp_path / "same.json"
    copy.write_text(json.dumps(data), encoding="utf-8")
    assert load_trace(copy).decisions_hash == data["decisions_hash"]


@pytest.mark.parametrize("edit", sorted(EDITS))
@pytest.mark.parametrize("run_id", RUN_IDS)
def test_an_edited_copy_fails_the_hash_check(run_id: str, edit: str, tmp_path: Path) -> None:
    data = json.loads((TRACES / f"{run_id}.json").read_text(encoding="utf-8"))
    EDITS[edit](data)
    path = tmp_path / "edited.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="trace was edited"):
        load_trace(path)


# ------------------------------------------------------------------ who may open what
def test_the_support_viewer_cannot_open_the_engineer_run_but_engineer_and_compliance_can() -> None:
    trace = load("r3_injection")
    assert trace.header.role == "engineer"
    assert not can_view("support", "engineer")
    assert can_view("engineer", "engineer") and can_view("compliance", "engineer")
    with pytest.raises(ReplayNotAllowed):
        replay_run(trace, "support")
    for viewer in ("engineer", "compliance"):
        result = replay_run(trace, viewer)
        assert result.viewer_role == viewer and result.recorded_role == "engineer"


def test_a_replay_runs_every_tool_for_the_viewer(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    original = ToolRuntime.call

    def spy(self: ToolRuntime, name: str, arguments: dict[str, Any]):  # type: ignore[no-untyped-def]
        seen.append(self.principal.role)
        return original(self, name, arguments)

    monkeypatch.setattr(ToolRuntime, "call", spy)
    replay_run(load("r1_conflict"), "compliance")
    assert seen and set(seen) == {"compliance"}


# ------------------------------------------------------------------ the recording log
def test_the_recording_log_lists_every_kept_run_with_its_trace_numbers() -> None:
    text = LOG.read_text(encoding="utf-8")
    for run_id in RUN_IDS:
        trace = load(run_id)
        h = trace.header
        assert run_id in text
        section = text.split(f"## {run_id}", 1)[1].split("\n## ", 1)[0]
        assert f"kept: attempt {h.attempts_note.split()[1]}" in section
        assert h.date in section and h.model in section and h.commit[:10] in section
        assert f"{h.steps} steps" in section
        assert f"{h.usage.input_tokens} input" in section
        assert f"{h.usage.output_tokens} output" in section
