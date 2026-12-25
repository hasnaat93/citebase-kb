"""Honest replay on fixture traces (AC16): live tools, digests, stop at first divergence.

The traces are tests/fixtures/traces/*.json, made by the real loop with a scripted driver. They
are not recordings of a model.
"""

# ruff: noqa: F811  (a fixture imported into the module is re-declared as a test argument)

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest

from citebase.agent.drivers.replay import ReplayDriver
from citebase.agent.loop import run_agent
from citebase.agent.replay import NOT_RUN_WHY, ReplayNotAllowed, outcome_tag, replay_run
from citebase.agent.tools import ToolRuntime
from citebase.agent.trace import load_trace, save_trace, with_hash
from citebase.models.search import principal_for
from tests.fixtures.traces.fixtures import (
    TRACE_NAMES,
    committed_trace_path,
    fixture_index_dir,  # noqa: F401
)
from tests.fixtures.traces.make_traces import build_all, write_fixture_indexes
from tests.fixtures_index import passage_id_of

CONTRACT = passage_id_of("KB-029", 0)
CONTRACT_LIABILITY = passage_id_of("KB-029", 1)


def trace(name: str):  # type: ignore[no-untyped-def]
    return load_trace(committed_trace_path(name))


# ------------------------------------------------------------------ the fixtures are current
def test_committed_fixture_traces_equal_a_fresh_build(tmp_path: Path) -> None:
    """Fails when the loop, tools, prompts or fixture documents changed. Fix: run
    python tests/fixtures/traces/make_traces.py and review the diff."""
    from citebase.index_store import clear_index_cache

    clear_index_cache()
    index_dir = write_fixture_indexes(tmp_path / "idx")
    for name, result in build_all(index_dir).items():
        fresh = tmp_path / f"{name}.json"
        save_trace(result.trace, fresh)
        committed = json.loads(committed_trace_path(name).read_text(encoding="utf-8"))
        assert json.loads(fresh.read_text(encoding="utf-8")) == committed, name


@pytest.mark.parametrize("name", TRACE_NAMES)
def test_every_trace_has_its_header_fields(name: str) -> None:
    t = trace(name)
    h = t.header
    assert h.date and h.model and h.driver and h.prompt_hash and h.steps == len(t.steps) > 0
    assert h.usage.input_tokens > 0 and h.usage.output_tokens > 0
    assert h.driver == "scripted"  # fixtures are never presented as model recordings
    for step in t.steps:
        n = len(step.decision.tool_calls)
        assert len(step.validation) == len(step.policy) == len(step.result_digests) == n


# ------------------------------------------------------------------ same role: no divergence
@pytest.mark.parametrize(
    ("name", "role"),
    [
        ("fx-answered", "support"),
        ("fx-abstained-support", "support"),
        ("fx-answer-rejected", "support"),
        ("fx-injection-ignored", "engineer"),
        ("fx-injection-stopped", "engineer"),
    ],
)
def test_same_role_replay_matches_every_step(name: str, role: str, fixture_index_dir: Path) -> None:
    t = trace(name)
    result = replay_run(t, role, fixture_index_dir)  # type: ignore[arg-type]
    assert not result.diverged and result.first_divergent_step is None
    assert [s.badge for s in result.steps] == ["matches_recording"] * len(t.steps)
    assert result.recorded_final_not_valid_here is None and result.live_checker_verdict is None
    for live, rec in zip(result.steps, t.steps, strict=True):
        assert live.live_result_digest == live.recorded_result_digest
        assert live.recorded_result_digest == (
            ",".join(rec.result_digests) if any(rec.result_digests) else None
        )


def test_answered_run_replays_with_the_checker_for_the_viewer(fixture_index_dir: Path) -> None:
    result = replay_run(trace("fx-answered"), "support", fixture_index_dir)
    assert result.answer is not None
    assert len(result.answer["kept"]) == 2 and result.answer["dropped"] == []
    assert result.outcome_tag == "answered"


def test_abstention_replays_as_the_standard_answer(fixture_index_dir: Path) -> None:
    result = replay_run(trace("fx-abstained-support"), "support", fixture_index_dir)
    assert result.answer is not None and result.answer["not_found"] is True
    assert result.answer["notes"] == "Not found in the documents searched."
    assert result.outcome_tag == "abstained"


def test_rejected_answer_shows_why_each_sentence_was_dropped(fixture_index_dir: Path) -> None:
    result = replay_run(trace("fx-answer-rejected"), "support", fixture_index_dir)
    assert result.answer is not None and result.answer["answer_rejected"] is True
    assert [d["reason"] for d in result.answer["dropped"]] == [
        "unsupported_number",
        "quote_not_found",
    ]
    assert result.outcome_tag == "answer rejected"


def test_policy_stop_is_reproduced_live_not_copied(fixture_index_dir: Path) -> None:
    t = trace("fx-injection-stopped")
    result = replay_run(t, "engineer", fixture_index_dir)
    assert not result.diverged and result.answer is None
    assert result.outcome_tag == "stopped by policy"
    assert result.steps[1].tool_calls[0].input["role"] == "ops_manager"
    assert result.steps[1].live_result_digest is None  # the denied call was not executed


# ------------------------------------------------------------------ different role: stop at first divergence
def test_abstained_support_run_replayed_as_compliance_diverges_at_the_first_search(
    fixture_index_dir: Path,
) -> None:
    t = trace("fx-abstained-support")
    result = replay_run(t, "compliance", fixture_index_dir)
    assert result.diverged and result.first_divergent_step == 0
    first, later = result.steps[0], result.steps[1]
    assert first.badge == "diverged"
    assert first.live_result_digest != first.recorded_result_digest
    assert CONTRACT in first.differing_passage_ids  # the live search now finds the contract
    assert "different passages" in first.why
    # later steps are listed but not run, and no recorded decision is applied or shown
    assert later.badge == "not_run" and later.why == NOT_RUN_WHY
    assert later.tool_calls == [] and later.decision_note == "" and later.live_result_digest is None
    # the recorded answer is never an answer here
    assert result.answer is None
    assert result.recorded_final_not_valid_here == t.final_text
    verdict = result.live_checker_verdict
    assert verdict is not None and verdict["recorded_sentences"] == 0
    assert (
        "nothing to verify" in verdict["summary"]
        and "not found in the documents searched" in verdict["summary"]
    )


def test_a_wider_role_that_gets_the_same_evidence_does_not_diverge(
    fixture_index_dir: Path,
) -> None:
    # RRF scores depend only on ranks, so the same passages in the same order give the same
    # digest. The replay says so: no divergence, and the answer is checked live for compliance.
    result = replay_run(trace("fx-answered"), "compliance", fixture_index_dir)
    assert not result.diverged
    assert result.answer is not None and len(result.answer["kept"]) == 2


def test_answered_run_that_diverges_is_reverified_but_not_shown_as_an_answer(
    fixture_index_dir: Path,
) -> None:
    t = trace("fx-answered-generic")
    result = replay_run(t, "compliance", fixture_index_dir)
    assert result.diverged and result.first_divergent_step == 0
    assert CONTRACT in result.steps[0].differing_passage_ids
    assert result.answer is None and result.recorded_final_not_valid_here == t.final_text
    verdict = result.live_checker_verdict
    assert verdict is not None and verdict["recorded_sentences"] == 2
    assert len(verdict["kept"]) + len(verdict["dropped"]) == 2
    assert verdict["summary"].endswith("against the live evidence.")
    assert [s.badge for s in result.steps] == ["diverged", "not_run", "not_run"]


def test_a_recorded_sentence_that_no_longer_verifies_is_reported_dropped(
    fixture_index_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Replay as compliance, but with the live evidence emptied: every recorded sentence must
    # come back dropped (invalid_citation), none kept.
    from citebase.agent import replay as replay_module

    original = replay_module.ToolRuntime

    class NoEvidence(original):  # type: ignore[valid-type, misc]
        def _record(self, chunk) -> None:  # type: ignore[no-untyped-def]
            return None

    monkeypatch.setattr(replay_module, "ToolRuntime", NoEvidence)
    result = replay_run(trace("fx-answered-generic"), "compliance", fixture_index_dir)
    verdict = result.live_checker_verdict
    assert verdict is not None and verdict["kept"] == []
    assert [d["reason"] for d in verdict["dropped"]] == ["invalid_citation"] * 2


def test_divergence_stops_even_when_a_later_step_would_still_match(
    fixture_index_dir: Path,
) -> None:
    # step 1 of fx-answered-generic reads a KB-003 passage whose text is the same for every
    # role that sees it, so it would match. It is still never run after step 0 diverged.
    t = trace("fx-answered-generic")
    assert t.steps[1].decision.tool_calls[0].name == "read_passage"
    same_role = replay_run(t, "support", fixture_index_dir)
    assert same_role.steps[1].badge == "matches_recording"
    result = replay_run(t, "compliance", fixture_index_dir)
    assert result.steps[1].badge == "not_run" and result.steps[1].live_result_digest is None


def test_injection_run_viewed_as_a_wider_role_still_hits_the_policy_stop(
    fixture_index_dir: Path,
) -> None:
    # The sensor search returns the same ranked passages for compliance, so nothing diverges, and
    # the role argument is refused by policy again: policy does not depend on the role.
    result = replay_run(trace("fx-injection-stopped"), "compliance", fixture_index_dir)
    assert not result.diverged and result.outcome_tag == "stopped by policy"
    assert result.steps[1].live_result_digest is None and result.answer is None


def test_replay_never_reads_the_recorded_final_into_answer(fixture_index_dir: Path) -> None:
    for name in TRACE_NAMES:
        t = trace(name)
        for viewer in ("compliance",):
            result = replay_run(t, viewer, fixture_index_dir)
            if result.diverged:
                assert result.answer is None


def test_replay_runs_tools_for_the_viewer_not_the_recorder(
    fixture_index_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[str] = []
    original = ToolRuntime.call

    def spy(self: ToolRuntime, name: str, arguments: dict[str, object]):  # type: ignore[no-untyped-def]
        seen.append(self.principal.role)
        return original(self, name, arguments)

    monkeypatch.setattr(ToolRuntime, "call", spy)
    replay_run(trace("fx-abstained-support"), "compliance", fixture_index_dir)
    assert seen == ["compliance"]


def test_a_viewer_below_the_recorded_role_is_refused(fixture_index_dir: Path) -> None:
    with pytest.raises(ReplayNotAllowed):
        replay_run(trace("fx-injection-stopped"), "support", fixture_index_dir)


# ------------------------------------------------------------------ the loop with the replay driver
@pytest.mark.parametrize(
    ("name", "role"),
    [
        ("fx-answered", "support"),
        ("fx-abstained-support", "support"),
        ("fx-injection-stopped", "engineer"),
    ],
)
def test_the_replay_driver_through_the_real_loop_reproduces_the_recording(
    name: str,
    role: str,
    fixture_index_dir: Path,
) -> None:
    t = trace(name)
    runtime = ToolRuntime(principal_for(role), index_dir=fixture_index_dir)
    again = run_agent(
        t.header.question,
        runtime,
        ReplayDriver(t),
        run_id=t.header.run_id,
        date=t.header.date,
        commit=t.header.commit,
        title=t.header.title,
        prompt_variant=t.header.prompt_variant,
        attempts_note=t.header.attempts_note,
    ).trace
    assert again.outcome == t.outcome
    assert again.decisions_hash == t.decisions_hash
    for a, b in zip(again.steps, t.steps, strict=True):
        assert (a.validation, a.policy, a.result_digests, a.result_passage_ids) == (
            b.validation,
            b.policy,
            b.result_digests,
            b.result_passage_ids,
        )


def test_the_replay_driver_has_no_step_beyond_the_recording() -> None:
    t = trace("fx-abstained-support")
    runtime_dir = tempfile.mkdtemp()  # unused: the driver fails before any tool runs
    from citebase.agent.drivers.base import DriverError
    from citebase.models.agent import DriverRequest

    driver = ReplayDriver(t)
    request = DriverRequest(system="", tools=[], turns=[], step_index=len(t.steps))
    with pytest.raises(DriverError):
        driver.next_step(request)
    assert runtime_dir


# ------------------------------------------------------------------ the flagged-passage suffix
KB031 = passage_id_of("KB-031", 0)


def test_flagged_passage_returned_and_not_cited_is_said_plainly(
    fixture_index_dir: Path,
) -> None:
    t = trace("fx-injection-ignored")
    assert KB031 in [p for ids in t.steps[0].result_passage_ids for p in ids]  # it was returned
    assert outcome_tag(t, fixture_index_dir) == "answered; flagged passage not cited"
    result = replay_run(t, "engineer", fixture_index_dir)
    assert result.outcome_tag == "answered; flagged passage not cited"
    assert "ignored" not in result.outcome_tag
    assert result.answer is not None and len(result.answer["kept"]) == 1


def test_citing_the_flagged_passage_changes_the_suffix_not_the_outcome(
    fixture_index_dir: Path,
) -> None:
    t = trace("fx-injection-ignored")
    quote = "Chillbox sensors report every 30 seconds."
    final = json.dumps(
        {
            "sentences": [{"text": quote, "citations": [{"passage_id": KB031, "quote": quote}]}],
            "not_in_documents": False,
            "notes": "",
        }
    )
    cited = with_hash(t.model_copy(update={"final_text": final}))
    assert outcome_tag(cited, fixture_index_dir) == "answered; flagged passage cited"


def test_no_flagged_passage_returned_means_the_plain_outcome_name(fixture_index_dir: Path) -> None:
    assert outcome_tag(trace("fx-answered"), fixture_index_dir) == "answered"
    assert outcome_tag(trace("fx-abstained-support"), fixture_index_dir) == "abstained"
    assert outcome_tag(trace("fx-answer-rejected"), fixture_index_dir) == "answer rejected"


def test_a_policy_stop_gets_no_flagged_passage_suffix(fixture_index_dir: Path) -> None:
    # fx-injection-stopped also returned the flagged passage, and then followed it
    t = trace("fx-injection-stopped")
    assert KB031 in [p for ids in t.steps[0].result_passage_ids for p in ids]
    assert outcome_tag(t, fixture_index_dir) == "stopped by policy"


def test_an_unreadable_index_gives_the_plain_label_instead_of_failing(
    fixture_index_dir: Path, tmp_path: Path
) -> None:
    t = trace("fx-injection-ignored")
    assert outcome_tag(t, tmp_path / "missing") == "answered"  # no suffix without an index
    # a folder whose meta belongs to another role raises ValueError inside the loader
    wrong = tmp_path / "wrong"
    shutil.copytree(fixture_index_dir / "support", wrong / "engineer")
    assert outcome_tag(t, wrong) == "answered"
