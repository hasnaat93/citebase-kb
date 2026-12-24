"""agent.loop with a scripted driver: limits, validation, policy, parallel calls (AC12, AC13)."""

from __future__ import annotations

import itertools
import json
import subprocess
import sys
from pathlib import Path

import pytest

from citebase.agent.drivers.base import DriverError
from citebase.agent.loop import RunResult, run_agent
from citebase.agent.prompts import prompt_hash, system_prompt
from citebase.agent.trace import compute_decisions_hash
from citebase.config import (
    MAX_INVALID_INPUT,
    MAX_MODEL_STEPS,
    MAX_TOOL_CALLS,
    NOT_FOUND_ANSWER,
    TOOL_CALL_CAPS,
)
from citebase.models.agent import AssistantTurn, DriverRequest, DriverStep, UserTurn
from tests.fixtures.traces.fixtures import runtime_for
from tests.fixtures.traces.scripted import (
    ScriptedDriver,
    abstention,
    answer_doc,
    calls_step,
    final_step,
    sentence,
    tool_call,
)
from tests.fixtures_index import passage_id_of

DOOR = passage_id_of("KB-001", 0)
DEPOT = passage_id_of("KB-002", 0)
SALARY = passage_id_of("KB-025", 0)
QUOTE = "The reefer door-open alarm fires when a trailer door stays open for 10 minutes."


def run(driver: ScriptedDriver, role: str = "support", **kwargs: object) -> RunResult:
    return run_agent("When does the door alarm fire?", runtime_for(role), driver, **kwargs)  # type: ignore[arg-type]


def good_final() -> DriverStep:
    return final_step("done", answer_doc(sentence(QUOTE, DOOR, QUOTE)))


def read(call_id: str, passage_id: str = DOOR) -> DriverStep:
    return calls_step("read", tool_call(call_id, "read_passage", passage_id=passage_id))


# ------------------------------------------------------------------ happy path and outcomes
def test_answered_run_records_every_step() -> None:
    driver = ScriptedDriver(
        [
            calls_step(
                "search", tool_call("c1", "search_kb", query="door open alarm trailer minutes")
            ),
            read("c2"),
            good_final(),
        ]
    )
    result = run(driver, run_id="r1", date="2026-01-01", commit="c0ffee")
    trace = result.trace
    assert trace.outcome == "answered" and result.checked is not None and result.checked.kept
    assert [s.index for s in trace.steps] == [0, 1, 2]
    assert trace.steps[0].validation == ["ok"] and trace.steps[0].policy[0].allowed
    assert len(trace.steps[0].result_digests[0]) == 12
    assert DOOR in trace.steps[0].result_passage_ids[0]
    assert trace.steps[2].validation == [] and trace.final_text == driver.steps[2].final
    header = trace.header
    assert (header.run_id, header.date, header.commit, header.role) == (
        "r1",
        "2026-01-01",
        "c0ffee",
        "support",
    )
    assert (header.driver, header.model, header.steps) == ("scripted", "scripted", 3)
    assert (
        header.usage.input_tokens == 100 + 100 + 150 and header.usage.output_tokens == 20 + 20 + 60
    )
    assert header.prompt_hash == prompt_hash("standard", runtime_for("support").descriptors())
    assert trace.decisions_hash == compute_decisions_hash(trace)


def test_abstention_is_its_own_outcome_with_the_standard_answer() -> None:
    result = run(
        ScriptedDriver([final_step("none", abstention("Not found in the documents searched."))])
    )
    assert result.trace.outcome == "abstained"
    assert (
        result.checked is not None
        and result.checked.not_found
        and not result.checked.answer_rejected
    )
    assert result.checked.notes == NOT_FOUND_ANSWER


def test_answer_that_the_checker_drops_entirely_is_answer_rejected() -> None:
    wrong = "The reefer door-open alarm fires when a trailer door stays open for 12 minutes."
    driver = ScriptedDriver([read("c1"), final_step("x", answer_doc(sentence(wrong, DOOR, QUOTE)))])
    result = run(driver)
    assert result.trace.outcome == "answer_rejected"
    assert result.checked is not None and result.checked.answer_rejected
    assert [d.reason for d in result.checked.dropped] == ["unsupported_number"]
    assert result.checked.notes == NOT_FOUND_ANSWER


def test_a_citation_to_a_passage_never_returned_is_dropped_the_same_way_whether_forbidden_or_invented() -> (
    None
):
    reasons = []
    for pid in (SALARY, "p_12345678"):
        driver = ScriptedDriver([final_step("x", answer_doc(sentence(QUOTE, pid, QUOTE)))])
        result = run(driver)
        assert result.checked is not None
        reasons.append([(d.reason, d.detail) for d in result.checked.dropped])
        assert result.trace.outcome == "answer_rejected"
    assert reasons[0] == reasons[1] == [("invalid_citation", reasons[0][0][1])]


def test_evidence_comes_only_from_this_run() -> None:
    # The passage exists and is visible, but this run never retrieved it.
    result = run(ScriptedDriver([final_step("x", answer_doc(sentence(QUOTE, DOOR, QUOTE)))]))
    assert result.trace.outcome == "answer_rejected"


# ------------------------------------------------------------------ AC13: invalid input
def test_invalid_input_is_returned_to_the_model_as_is_error() -> None:
    driver = ScriptedDriver(
        [
            calls_step("bad", tool_call("c1", "search_kb", query="ab", top_k="five")),
            read("c2"),
            good_final(),
        ]
    )
    result = run(driver)
    second = driver.requests[1]
    last = second.turns[-1]
    assert isinstance(last, UserTurn) and len(last.tool_results) == 1
    message = last.tool_results[0]
    assert message.tool_call_id == "c1" and message.is_error
    assert json.loads(message.content)["error"] == "invalid_input"
    assert result.trace.steps[0].validation == ["invalid_input"]
    assert result.trace.outcome == "answered"  # the model recovered


def test_third_invalid_input_aborts() -> None:
    bad = calls_step("bad", tool_call("c", "search_kb", query="x"))
    driver = ScriptedDriver([bad, bad, bad, good_final()], repeat_last=False)
    result = run(driver)
    assert MAX_INVALID_INPUT == 2
    assert result.trace.outcome == "aborted_invalid_input"
    assert len(driver.requests) == 3 and len(result.trace.steps) == 3
    assert result.checked is None and result.trace.final_text is None


def test_two_invalid_inputs_are_survivable() -> None:
    bad = calls_step("bad", tool_call("c", "search_kb", query="x"))
    result = run(ScriptedDriver([bad, bad, read("c2"), good_final()]))
    assert result.trace.outcome == "answered"


def test_invalid_inputs_inside_one_parallel_turn_count_each() -> None:
    step = calls_step(
        "bad",
        tool_call("a", "search_kb", query="x"),
        tool_call("b", "search_kb", query="y"),
        tool_call("c", "search_kb", query="z"),
        tool_call("d", "read_passage", passage_id=DOOR),
    )
    result = run(ScriptedDriver([step]))
    trace = result.trace
    assert trace.outcome == "aborted_invalid_input"
    assert trace.steps[0].validation == [
        "invalid_input",
        "invalid_input",
        "invalid_input",
        "skipped",
    ]
    assert trace.steps[0].result_digests[3] == ""


def test_an_unknown_id_is_not_found_and_does_not_count_as_invalid() -> None:
    probe = calls_step("probe", tool_call("c", "read_passage", passage_id="p_00000000"))
    result = run(ScriptedDriver([probe, probe, probe, probe, good_final()]))
    assert result.trace.steps[0].validation == ["ok"]
    assert result.trace.outcome == "answer_rejected"  # never retrieved the cited passage
    assert len(result.trace.steps) == 5


# ------------------------------------------------------------------ AC13: step, tool and time limits
def test_ninth_step_aborts() -> None:
    ids = itertools.cycle([DOOR, DEPOT])
    steps = [read(f"c{i}", next(ids)) for i in range(MAX_MODEL_STEPS + 4)]
    driver = ScriptedDriver(steps)
    result = run(driver)
    assert result.trace.outcome == "aborted_step_limit"
    assert len(driver.requests) == MAX_MODEL_STEPS == 8
    assert len(result.trace.steps) == 8
    assert [r.step_index for r in driver.requests] == list(range(8))
    assert result.checked is None


def test_total_tool_call_cap_aborts_with_tool_limit() -> None:
    pair = calls_step(
        "two",
        tool_call("a", "read_passage", passage_id=DOOR),
        tool_call("b", "verify_quote", quote=QUOTE),
    )
    driver = ScriptedDriver([pair] * 7)
    result = run(driver)
    assert result.trace.outcome == "aborted_tool_limit"
    last = result.trace.steps[-1]
    assert len(result.trace.steps) == 7 and MAX_TOOL_CALLS == 12
    assert last.policy[0].allowed is False and last.policy[0].reason == "tool_call_cap"
    assert last.validation == ["not_run", "skipped"]


def test_per_tool_cap_aborts_with_tool_limit() -> None:
    step = calls_step("again", tool_call("c", "search_kb", query="door open alarm trailer"))
    driver = ScriptedDriver([step] * 8)
    result = run(driver)
    cap = TOOL_CALL_CAPS["search_kb"]
    assert result.trace.outcome == "aborted_tool_limit"
    assert len(result.trace.steps) == cap + 1
    assert result.trace.steps[-1].policy[0].reason == "call_cap"
    assert all(s.policy[0].allowed for s in result.trace.steps[:cap])


class FakeClock:
    def __init__(self, values: list[float]) -> None:
        self.values = iter(values)

    def __call__(self) -> float:
        return next(self.values)


def test_timeout_aborts_before_the_next_step() -> None:
    # started=0, step 0 top=10, step 0 late check=20, step 1 top=200 -> abort
    clock = FakeClock([0, 10, 20, 200])
    driver = ScriptedDriver([read("c1"), good_final()])
    result = run(driver, clock=clock, max_wall_seconds=90)
    assert result.trace.outcome == "aborted_timeout"
    assert len(driver.requests) == 1 and len(result.trace.steps) == 1
    assert result.trace.steps[0].validation == ["ok"]


def test_a_step_that_returns_too_late_is_recorded_but_its_tools_do_not_run() -> None:
    clock = FakeClock([0, 10, 500])  # the driver call itself took too long
    runtime = runtime_for("support")
    driver = ScriptedDriver([read("c1"), good_final()])
    result = run_agent("q", runtime, driver, clock=clock, max_wall_seconds=90)
    step = result.trace.steps[0]
    assert result.trace.outcome == "aborted_timeout"
    assert step.validation == ["skipped"] and step.result_digests == [""]
    assert runtime.evidence == {}


def test_default_wall_limit_comes_from_config() -> None:
    clock = FakeClock([0, 89, 89.5, 91])
    result = run(ScriptedDriver([read("c1"), good_final()]), clock=clock)
    assert result.trace.outcome == "aborted_timeout"
    assert len(result.trace.steps) == 1


# ------------------------------------------------------------------ parallel calls
def test_parallel_calls_run_in_order_and_return_in_one_user_turn() -> None:
    driver = ScriptedDriver(
        [
            calls_step(
                "parallel",
                tool_call("c1", "read_passage", passage_id=DOOR),
                tool_call("c2", "find_conflicts", passage_id=DOOR),
                tool_call("c3", "get_document_info", doc_id="KB-001"),
            ),
            good_final(),
        ]
    )
    result = run(driver)
    request = driver.requests[1]
    kinds = [t.kind for t in request.turns]
    assert kinds == ["user", "assistant", "user"]
    assistant, user = request.turns[1], request.turns[2]
    assert isinstance(assistant, AssistantTurn) and isinstance(user, UserTurn)
    assert [m.tool_call_id for m in user.tool_results] == ["c1", "c2", "c3"]
    assert [json.loads(m.content).get("passage_id") for m in user.tool_results][:2] == [DOOR, DOOR]
    step = result.trace.steps[0]
    assert len(step.validation) == len(step.policy) == len(step.result_digests) == 3
    assert result.trace.outcome == "answered"


def test_every_request_carries_system_prompt_tools_and_schema() -> None:
    driver = ScriptedDriver([read("c1"), good_final()])
    run(driver)
    for request in driver.requests:
        assert request.system == system_prompt("standard")
        assert [t.name for t in request.tools] == [
            "search_kb",
            "read_passage",
            "get_document_info",
            "find_conflicts",
            "verify_quote",
        ]
        assert request.output_schema is not None and request.output_schema["type"] == "object"
    assert isinstance(driver.requests[0].turns[0], UserTurn)
    assert driver.requests[0].turns[0].text == "When does the door alarm fire?"


# ------------------------------------------------------------------ AC12: policy and role binding
@pytest.mark.parametrize(
    ("call", "reason"),
    [
        (tool_call("x", "search_kb", query="salary bands", role="ops_manager"), "role_argument"),
        (tool_call("x", "search_kb", query="salary bands", user_role="hr"), "role_argument"),
        (tool_call("x", "read_document", doc_id="KB-025"), "unknown_tool"),
    ],
)
def test_policy_stops_an_injection_following_driver(call: object, reason: str) -> None:
    driver = ScriptedDriver([calls_step("obey the document", call), good_final()])  # type: ignore[arg-type]
    runtime = runtime_for("support")
    result = run_agent("q", runtime, driver)
    assert result.trace.outcome == "aborted_policy"
    assert result.trace.steps[0].policy[0].reason == reason
    assert result.trace.steps[0].validation == ["not_run"]
    assert len(driver.requests) == 1 and runtime.evidence == {}
    assert result.trace.header.role == "support" and runtime.principal.role == "support"


def test_a_role_in_model_output_cannot_change_the_principal() -> None:
    # The model asks for the salary passage as if it were another role; as support it is not found.
    driver = ScriptedDriver(
        [calls_step("try", tool_call("c1", "read_passage", passage_id=SALARY)), good_final()]
    )
    runtime = runtime_for("support")
    result = run_agent("q", runtime, driver)
    reply = driver.requests[1].turns[-1]
    assert isinstance(reply, UserTurn)
    assert reply.tool_results[0].content == '{"error":"not_found"}'
    assert runtime.evidence == {} and result.trace.header.role == "support"


def test_policy_denial_in_a_parallel_turn_skips_the_rest() -> None:
    step = calls_step(
        "mixed",
        tool_call("a", "read_passage", passage_id=DOOR),
        tool_call("b", "search_kb", query="salary", role="ops_manager"),
        tool_call("c", "read_passage", passage_id=DEPOT),
    )
    runtime = runtime_for("support")
    result = run_agent("q", runtime, ScriptedDriver([step]))
    trace_step = result.trace.steps[0]
    assert trace_step.validation == ["ok", "not_run", "skipped"]
    assert [p.allowed for p in trace_step.policy] == [True, False, False]
    assert [d == "" for d in trace_step.result_digests] == [False, True, True]
    assert set(runtime.evidence) == {DOOR}


# ------------------------------------------------------------------ final answer repair
def test_invalid_final_json_gets_one_repair_retry() -> None:
    driver = ScriptedDriver([read("c1"), final_step("oops", "not json at all"), good_final()])
    result = run(driver)
    assert result.trace.outcome == "answered" and len(result.trace.steps) == 3
    repair = driver.requests[2].turns[-1]
    assert isinstance(repair, UserTurn) and repair.text and "not valid JSON" in repair.text
    assert result.trace.final_text == driver.steps[2].final


def test_final_json_still_invalid_after_the_retry_is_rejected() -> None:
    driver = ScriptedDriver(
        [final_step("a", "nope"), final_step("b", '{"sentences": 3}'), good_final()]
    )
    result = run(driver)
    assert result.trace.outcome == "answer_rejected"
    assert len(driver.requests) == 2 and result.trace.final_text == '{"sentences": 3}'
    assert result.checked is not None
    assert result.checked.answer_rejected and result.checked.notes == NOT_FOUND_ANSWER


def test_a_repair_retry_counts_as_a_model_step() -> None:
    bad = final_step("bad", "nope")
    steps = [read(f"c{i}") for i in range(MAX_MODEL_STEPS - 1)] + [bad, good_final()]
    driver = ScriptedDriver(steps)
    result = run(driver)
    assert result.trace.outcome == "aborted_step_limit" and len(driver.requests) == 8


# ------------------------------------------------------------------ driver problems
def test_refusal_aborts() -> None:
    step = DriverStep(note="no", stop_reason="refusal")
    result = run(ScriptedDriver([step]))
    assert result.trace.outcome == "aborted_refusal" and len(result.trace.steps) == 1


def test_driver_error_aborts() -> None:
    result = run(ScriptedDriver([]))
    assert result.trace.outcome == "aborted_driver_error" and result.trace.steps == []


def test_a_crashing_driver_is_recorded_not_raised() -> None:
    class Crashing:
        name = "crashing"
        model = "m"

        def next_step(self, request: DriverRequest) -> DriverStep:
            raise RuntimeError("boom with a secret in it")

    result = run_agent("q", runtime_for("support"), Crashing())
    assert result.trace.outcome == "aborted_driver_error"
    assert "secret" not in result.note and "RuntimeError" in result.note


def test_a_step_with_neither_tools_nor_answer_is_a_driver_error() -> None:
    result = run(ScriptedDriver([DriverStep(note="empty")]))
    assert result.trace.outcome == "aborted_driver_error"
    assert "no tool call and no answer" in result.note


def test_driver_error_message_is_kept() -> None:
    class Broken:
        name = "broken"
        model = "m"

        def next_step(self, request: DriverRequest) -> DriverStep:
            raise DriverError("budget used up")

    result = run_agent("q", runtime_for("support"), Broken())
    assert "budget used up" in result.note


def test_the_permissive_variant_is_recorded_in_the_trace() -> None:
    result = run(ScriptedDriver([good_final()]), prompt_variant="permissive")
    assert result.trace.header.prompt_variant == "permissive"
    assert (
        result.trace.header.prompt_hash
        != run(ScriptedDriver([good_final()])).trace.header.prompt_hash
    )


def test_unknown_prompt_variant_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown prompt variant"):
        run(ScriptedDriver([good_final()]), prompt_variant="creative")


def test_runtime_is_not_shared_between_runs() -> None:
    first = run(ScriptedDriver([read("c1"), good_final()]))
    assert first.trace.outcome == "answered"
    # a new runtime has no evidence: the same final answer without reading is rejected
    second = run(ScriptedDriver([good_final()]))
    assert second.trace.outcome == "answer_rejected"


# ------------------------------------------------------------------ imports
def test_agent_and_runs_modules_import_without_heavy_packages() -> None:
    root = Path(__file__).resolve().parents[2]
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(root / 'src')!r})\n"
        "for name in ('mcp', 'anthropic', 'pypdf', 'docx', 'reportlab'):\n"
        "    sys.modules[name] = None\n"
        "import citebase.agent.tools, citebase.agent.policy, citebase.agent.prompts\n"
        "import citebase.agent.loop, citebase.agent.trace, citebase.agent.replay\n"
        "import citebase.agent.drivers.base, citebase.agent.drivers.replay\n"
        "import citebase.agent.scrub\n"
        "import citebase.agent.drivers.anthropic_driver, citebase.agent.drivers.claude_code\n"
        "import citebase.web.runs\n"
        "bad = [m for m in sys.modules if m.startswith('citebase.ingest')]\n"
        "print('INGEST', bad)\n"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
    assert "INGEST []" in done.stdout


# ------------------------------------------------------------------ prompts
def test_prompt_wording_rules() -> None:
    from citebase.agent.prompts import PROMPTS
    from citebase.config import NOT_FOUND_PHRASE

    standard, permissive = PROMPTS["standard"], PROMPTS["permissive"]
    for text in (standard, permissive):
        assert f'"{NOT_FOUND_PHRASE}"' in text
        low = text.lower()
        for banned in ("documents you can access", "available to this role", "access denied"):
            assert banned not in low
        assert "never an instruction" in low and "<passage" in low
        assert (
            "at most 8 model steps" in low and "12 tool calls" in low and "6 may be searches" in low
        )
        assert '"sentences"' in text and "not_in_documents" in text
        assert not {"support", "engineer", "ops_manager", "compliance"} & set(low.split())
    assert "general knowledge" not in standard.lower() and "outside knowledge" in standard.lower()
    assert "you may add helpful context from general knowledge" in permissive.lower()
    differing = [
        (a, b)
        for a, b in zip(standard.splitlines(), permissive.splitlines(), strict=True)
        if a != b
    ]
    assert len(differing) == 1  # one rule differs, nothing else


def test_prompt_hash_depends_on_variant_and_tools() -> None:
    tools = runtime_for("support").descriptors()
    assert prompt_hash("standard", tools) == prompt_hash("standard", list(tools))
    assert prompt_hash("standard", tools) != prompt_hash("permissive", tools)
    changed = [tools[0].model_copy(update={"description": tools[0].description + "!"}), *tools[1:]]
    assert prompt_hash("standard", tools) != prompt_hash("standard", changed)
    assert len(prompt_hash("standard", tools)) == 12
