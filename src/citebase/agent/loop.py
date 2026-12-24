"""The agent loop: owned by this repo, model driver swappable (plan 3.7, AC13).

Owner: agent-core worker. run_agent asks the driver for the next step, runs the policy check,
validates tool input, runs the tool, appends ALL results of one assistant turn in ONE user turn,
and repeats with limits: config.MAX_MODEL_STEPS, MAX_TOOL_CALLS, MAX_WALL_SECONDS,
MAX_INVALID_INPUT (third aborts with aborted_invalid_input), TOOL_OUTPUT_CHARS, one repair retry
for an invalid final JSON, then the checker. Everything is appended to the Trace.
Tools, validators, policy and checker run for real under every driver, including replay.

Rules (tested):

* One executor, execute_tool_calls, handles a turn's tool calls for run_agent AND replay_run, so
  a recording and its replay cannot drift apart.
* Per tool call, in order: policy on the raw arguments, then schema validation inside the tool
  runtime, then the tool. `validation`, `policy`, `result_digests` and `result_passage_ids` of a
  TraceStep have exactly one entry per tool call. A call that was not executed (policy denial,
  or skipped because an earlier call ended the run) has validation "not_run" or "skipped", a
  denied PolicyDecision, an empty digest and no passage ids.
* A policy denial ends the run (aborted_policy for an unknown tool or a role-like argument,
  aborted_tool_limit for a cap). An invalid input goes back to the model as is_error; the third
  one ends the run (aborted_invalid_input). A forbidden, unknown or malformed id is just a
  not_found result.
* The wall-clock limit is checked before each model step and again right after the driver
  returns. A step that came back too late is recorded, but its tool calls are not run.
* The step limit: MAX_MODEL_STEPS driver calls. If the eighth step still asks for tools, they
  run, and the run then ends with aborted_step_limit instead of a ninth call. A repair retry
  for an invalid final answer counts as a model step.
* A final answer that is still not valid JSON after the repair retry ends as answer_rejected
  with the standard not-found answer: the model gave an answer and none of it survived.
* The principal is the runtime's. Nothing in model output can change it.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date as _date

from citebase.agent.drivers.base import Driver, DriverError
from citebase.agent.policy import (
    DENY_TOOL_CAP,
    DENY_TOTAL_CAP,
    RunCounters,
    check_policy,
)
from citebase.agent.prompts import prompt_hash, system_prompt
from citebase.agent.tools import ToolRuntime, digest_of
from citebase.agent.trace import digest12, with_hash
from citebase.answer.checker import check_answer
from citebase.answer.schema import answer_json_schema, parse_answer
from citebase.config import (
    FINAL_REPAIR_RETRIES,
    MAX_INVALID_INPUT,
    MAX_MODEL_STEPS,
    MAX_WALL_SECONDS,
    NOT_FOUND_ANSWER,
)
from citebase.models.agent import (
    AssistantTurn,
    DriverRequest,
    PolicyDecision,
    RunOutcome,
    ToolCall,
    ToolResultMsg,
    Trace,
    TraceHeader,
    TraceStep,
    Turn,
    Usage,
    UserTurn,
)
from citebase.models.answer import CheckedAnswer

__all__ = ["RunResult", "TurnExecution", "execute_tool_calls", "run_agent"]

VALIDATION_OK = "ok"
VALIDATION_INVALID = "invalid_input"
VALIDATION_NOT_RUN = "not_run"
VALIDATION_SKIPPED = "skipped"
POLICY_SKIPPED = "skipped_after_abort"

REPAIR_MESSAGE = (
    "Your final answer was not accepted: {problem}. Reply again with the corrected JSON only."
)


@dataclass
class RunResult:
    trace: Trace
    checked: CheckedAnswer | None
    # Set when the run ended without a checked answer: a short plain reason for the operator.
    note: str = ""


@dataclass
class TurnExecution:
    """What happened to the tool calls of one assistant turn. All lists have one entry per call."""

    validation: list[str] = field(default_factory=list)
    policy: list[PolicyDecision] = field(default_factory=list)
    digests: list[str] = field(default_factory=list)
    passage_ids: list[list[str]] = field(default_factory=list)
    results: list[ToolResultMsg] = field(default_factory=list)  # executed calls only
    abort: RunOutcome | None = None


def _skip(execution: TurnExecution, validation: str, policy: PolicyDecision) -> None:
    execution.validation.append(validation)
    execution.policy.append(policy)
    execution.digests.append("")
    execution.passage_ids.append([])


def skipped_execution(calls: Sequence[ToolCall]) -> TurnExecution:
    """No call was run (the step arrived too late, or the run had already ended)."""
    execution = TurnExecution()
    for _ in calls:
        _skip(execution, VALIDATION_SKIPPED, PolicyDecision(allowed=False, reason=POLICY_SKIPPED))
    return execution


def execute_tool_calls(
    calls: Sequence[ToolCall], runtime: ToolRuntime, counters: RunCounters
) -> TurnExecution:
    """Run the calls of one turn in order: policy, then validation and the tool. Stops at the
    first call that ends the run; the remaining calls are recorded as skipped."""
    execution = TurnExecution()
    for call in calls:
        if execution.abort is not None:
            _skip(
                execution, VALIDATION_SKIPPED, PolicyDecision(allowed=False, reason=POLICY_SKIPPED)
            )
            continue
        decision = check_policy(call.name, call.input, counters)
        if not decision.allowed:
            _skip(execution, VALIDATION_NOT_RUN, decision)
            capped = decision.reason in (DENY_TOOL_CAP, DENY_TOTAL_CAP)
            execution.abort = "aborted_tool_limit" if capped else "aborted_policy"
            continue
        counters.tool_calls += 1
        counters.per_tool[call.name] = counters.per_tool.get(call.name, 0) + 1
        result = runtime.call(call.name, call.input)
        invalid = result.error_code == "invalid_input"
        execution.validation.append(VALIDATION_INVALID if invalid else VALIDATION_OK)
        execution.policy.append(decision)
        execution.digests.append(digest_of(result))
        execution.passage_ids.append(list(result.passage_ids))
        execution.results.append(
            ToolResultMsg(tool_call_id=call.id, content=result.text, is_error=result.is_error)
        )
        if invalid:
            counters.invalid_inputs += 1
            if counters.invalid_inputs > MAX_INVALID_INPUT:
                execution.abort = "aborted_invalid_input"
    return execution


def _total_usage(steps: Sequence[TraceStep]) -> Usage:
    total = Usage()
    for step in steps:
        u = step.decision.usage
        total = Usage(
            input_tokens=total.input_tokens + u.input_tokens,
            output_tokens=total.output_tokens + u.output_tokens,
            cache_read_tokens=total.cache_read_tokens + u.cache_read_tokens,
            cache_write_tokens=total.cache_write_tokens + u.cache_write_tokens,
            cost_usd=round(total.cost_usd + u.cost_usd, 6),
        )
    return total


def run_agent(
    question: str,
    runtime: ToolRuntime,
    driver: Driver,
    *,
    title: str = "",
    prompt_variant: str = "standard",
    model: str = "",
    max_wall_seconds: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    run_id: str = "",
    date: str = "",
    commit: str = "",
    attempts_note: str = "",
) -> RunResult:
    tools = runtime.descriptors()
    system = system_prompt(prompt_variant)
    schema = answer_json_schema()
    limit = MAX_WALL_SECONDS if max_wall_seconds is None else max_wall_seconds
    started = clock()
    counters = RunCounters()
    turns: list[Turn] = [UserTurn(text=question)]
    steps: list[TraceStep] = []
    outcome: RunOutcome = "answered"
    final_text: str | None = None
    checked: CheckedAnswer | None = None
    note = ""
    repairs = 0

    def timed_out() -> bool:
        return clock() - started > limit

    while True:
        if counters.steps >= MAX_MODEL_STEPS:
            outcome, note = "aborted_step_limit", "the model did not finish within the step limit"
            break
        if timed_out():
            outcome, note = "aborted_timeout", "the wall-clock limit was reached"
            break
        request = DriverRequest(
            system=system,
            tools=tools,
            turns=list(turns),
            step_index=counters.steps,
            output_schema=schema,
        )
        try:
            step = driver.next_step(request)
        except DriverError as exc:
            outcome, note = "aborted_driver_error", f"driver error: {exc}"
            break
        except Exception as exc:  # a driver is outside code: any failure ends the run, recorded
            outcome, note = "aborted_driver_error", f"driver failed: {type(exc).__name__}"
            break
        counters.steps += 1
        late = timed_out()
        record = TraceStep(index=len(steps), decision=step)

        if step.stop_reason == "refusal":
            steps.append(record)
            outcome, note = "aborted_refusal", "the model refused"
            break

        if step.tool_calls:
            execution = (
                skipped_execution(step.tool_calls)
                if late
                else execute_tool_calls(step.tool_calls, runtime, counters)
            )
            record.validation = execution.validation
            record.policy = execution.policy
            record.result_digests = execution.digests
            record.result_passage_ids = execution.passage_ids
            steps.append(record)
            if late:
                outcome, note = "aborted_timeout", "the wall-clock limit was reached"
                break
            if execution.abort is not None:
                outcome, note = execution.abort, "ended by the loop: " + _abort_reason(execution)
                break
            turns.append(AssistantTurn(step=step))
            turns.append(UserTurn(tool_results=execution.results))
            continue

        steps.append(record)
        if late:
            outcome, note = "aborted_timeout", "the wall-clock limit was reached"
            break
        if step.final is None:
            outcome, note = "aborted_driver_error", "the driver returned no tool call and no answer"
            break

        final_text = step.final
        try:
            answer = parse_answer(final_text)
        except ValueError as exc:
            if repairs < FINAL_REPAIR_RETRIES:
                repairs += 1
                turns.append(AssistantTurn(step=step))
                turns.append(UserTurn(text=REPAIR_MESSAGE.format(problem=str(exc))))
                continue
            outcome, note = "answer_rejected", f"the final answer stayed invalid: {exc}"
            checked = CheckedAnswer(
                kept=[], dropped=[], not_found=True, answer_rejected=True, notes=NOT_FOUND_ANSWER
            )
            break
        checked = check_answer(answer, runtime.evidence, runtime.principal)
        if checked.kept:
            outcome = "answered"
        elif checked.answer_rejected:
            outcome = "answer_rejected"
        else:
            outcome = "abstained"
        break

    if outcome.startswith("aborted"):
        final_text = None  # an aborted run has no final answer, valid or not
    trace = Trace(
        header=TraceHeader(
            run_id=run_id or "run-" + digest12(f"{question}|{runtime.principal.role}")[:8],
            title=title,
            role=runtime.principal.role,
            question=question,
            date=date or _date.today().isoformat(),
            model=model or driver.model,
            driver=driver.name,
            prompt_variant=prompt_variant,
            prompt_hash=prompt_hash(prompt_variant, tools),
            commit=commit,
            steps=len(steps),
            usage=_total_usage(steps),
            attempts_note=attempts_note,
        ),
        steps=steps,
        final_text=final_text,
        outcome=outcome,
    )
    return RunResult(trace=with_hash(trace), checked=checked, note=note)


def _abort_reason(execution: TurnExecution) -> str:
    for decision in execution.policy:
        if not decision.allowed and decision.reason != POLICY_SKIPPED:
            return decision.reason
    return "invalid_input"
