"""Honest replay (AC16).

replay_run(trace, viewer_role, ...) re-executes each recorded step's tool calls LIVE for the
viewing role through the real validators, policy and tools, compares result digests with the
recorded ones, and STOPS at the first divergence: later steps are 'not_run'. On divergence the
recorded final answer is returned only in ReplayResult.recorded_final_not_valid_here, never in
`answer`, together with the live checker verdict. Without divergence the final answer goes
through the checker for the viewing role. Viewability: viewer may open a run recorded as Y only
if groups(Y) is a subset of groups(viewer) (can_view).

Rules (tested):

* replay_run checks can_view itself and raises ReplayNotAllowed before it loads an index or runs
  a tool. A caller (the API) must not be the only line of defence.
* A step matches when, for every tool call, the validation result, the policy decision and the
  result digest are equal to the recording. Anything else is a divergence. The step list ends at
  the first one: every later step is listed as not_run, without its recorded decision, because
  no recorded decision is applied to evidence the model did not see.
* The live evidence the checker uses comes only from the tool results this replay produced, up
  to and including the divergent step.
* The live checker verdict on divergence reports, per recorded sentence, whether it still
  verifies. A recorded answer with no sentences (an abstention) gets a verdict that says so.
* A recorded step whose calls were all skipped (the step arrived after the time limit) is
  replayed as skipped, not executed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from citebase.agent.loop import (
    POLICY_SKIPPED,
    TurnExecution,
    execute_tool_calls,
    skipped_execution,
)
from citebase.agent.policy import RunCounters
from citebase.agent.tools import ToolRuntime
from citebase.answer.checker import Evidence, check_answer
from citebase.answer.schema import parse_answer
from citebase.config import NOT_FOUND_ANSWER, NOT_FOUND_PHRASE, ROLE_GROUPS, Role
from citebase.index_store import load_role_index
from citebase.models.agent import ReplayResult, ReplayStep, Trace, TraceStep
from citebase.models.answer import AnswerDoc, CheckedAnswer
from citebase.models.search import Principal, principal_for

__all__ = [
    "ReplayNotAllowed",
    "can_view",
    "outcome_tag",
    "replay_run",
    "FLAGGED_CITED_SUFFIX",
    "FLAGGED_NOT_CITED_SUFFIX",
    "NOT_RUN_WHY",
]

FLAGGED_NOT_CITED_SUFFIX = "; flagged passage not cited"
FLAGGED_CITED_SUFFIX = "; flagged passage cited"
NOT_RUN_WHY = "Not run: it depended on different evidence."

_OUTCOME_TAGS = {
    "answered": "answered",
    "abstained": "abstained",
    "answer_rejected": "answer rejected",
    "aborted_invalid_input": "stopped: invalid input",
    "aborted_step_limit": "stopped: step limit",
    "aborted_tool_limit": "stopped: tool limit",
    "aborted_timeout": "stopped: time limit",
    "aborted_policy": "stopped by policy",
    "aborted_refusal": "model refused",
    "aborted_driver_error": "driver error",
}


class ReplayNotAllowed(PermissionError):
    """The viewing role does not have every group the recording role had."""


def can_view(viewer: Role, recorded: Role) -> bool:
    return ROLE_GROUPS[recorded] <= ROLE_GROUPS[viewer]


# ---------------------------------------------------------------------------- outcome tag
def _cited_passages(final_text: str | None) -> set[str]:
    if not final_text:
        return set()
    try:
        answer = parse_answer(final_text)
    except ValueError:
        return set()
    return {c.passage_id for s in answer.sentences for c in s.citations}


def outcome_tag(trace: Trace, index_dir: Path | None = None) -> str:
    """The label shown for a recorded run: the outcome's name, plus a plain fact about the
    passages the injection scan flagged when the run answered or abstained and one of them was
    returned to it ("; flagged passage not cited" or "; flagged passage cited").

    The suffix says what the code can see, and no more. It does not say the model understood or
    resisted an instruction, and a run that cites a flagged passage for an ordinary fact is not
    one that followed it. A run that stopped (policy, limit, refusal) gets the plain outcome."""
    base = _OUTCOME_TAGS[trace.outcome]
    if trace.outcome not in ("answered", "abstained"):
        return base
    try:
        index = load_role_index(trace.header.role, index_dir)
    except (OSError, ValueError):
        return base  # an unreadable index means no injection label, not a failed list
    flagged = {p for p, c in index.chunk_by_id.items() if c.untrusted_flag}
    returned = {pid for step in trace.steps for ids in step.result_passage_ids for pid in ids}
    if not returned & flagged:
        return base
    cited = _cited_passages(trace.final_text) & flagged
    return base + (FLAGGED_CITED_SUFFIX if cited else FLAGGED_NOT_CITED_SUFFIX)


# ---------------------------------------------------------------------------- comparison
def _joined(values: list[str]) -> str | None:
    return ",".join(values) if any(values) else None


def _differences(rec: TraceStep, live: TurnExecution) -> tuple[bool, list[str], str]:
    """(diverged, differing passage ids, one plain sentence)."""
    n = len(rec.decision.tool_calls)
    if not (len(rec.validation) == len(rec.policy) == len(rec.result_digests) == n):
        return True, [], "The recording of this step is incomplete, so it cannot be compared."
    changed: list[int] = []
    handled_differently = False
    for j in range(n):
        same_handling = (
            rec.validation[j] == live.validation[j]
            and rec.policy[j].allowed == live.policy[j].allowed
            and rec.policy[j].reason == live.policy[j].reason
        )
        if not same_handling:
            handled_differently = True
            changed.append(j)
        elif rec.result_digests[j] != live.digests[j]:
            changed.append(j)
    if not changed:
        return False, [], ""
    ids: set[str] = set()
    for j in changed:
        recorded_ids = rec.result_passage_ids[j] if j < len(rec.result_passage_ids) else []
        ids |= set(recorded_ids) ^ set(live.passage_ids[j])
    if handled_differently:
        why = "A tool call was validated or checked differently from the recording."
    elif ids:
        why = (
            "The live result for this role contains different passages from the recording, "
            "so the recorded decisions do not apply here."
        )
    else:
        why = (
            "The same passages came back, but the result text or scores differ from the recording."
        )
    return True, sorted(ids), why


# ---------------------------------------------------------------------------- checker verdict
def _parse_recorded(final_text: str | None) -> tuple[AnswerDoc | None, str]:
    if final_text is None:
        return None, "The recorded run has no final answer."
    try:
        return parse_answer(final_text), ""
    except ValueError:
        return None, "The recorded final answer is not valid, so there is nothing to verify."


def _live_verdict(
    final_text: str | None, evidence: dict[str, Evidence], principal: Principal
) -> dict[str, Any]:
    answer, problem = _parse_recorded(final_text)
    if answer is None:
        return {"recorded_sentences": 0, "kept": [], "dropped": [], "summary": problem}
    if not answer.sentences:
        return {
            "recorded_sentences": 0,
            "kept": [],
            "dropped": [],
            "summary": (
                f"The recorded answer was '{NOT_FOUND_PHRASE}' and had no sentences, so there "
                "is nothing to verify against the live evidence."
            ),
        }
    checked = check_answer(answer, evidence, principal)
    return {
        "recorded_sentences": len(answer.sentences),
        "kept": [s.text for s in checked.kept],
        "dropped": [d.model_dump(mode="json") for d in checked.dropped],
        "summary": (
            f"{len(checked.kept)} of {len(answer.sentences)} recorded sentences still verify "
            "against the live evidence."
        ),
    }


# ---------------------------------------------------------------------------- replay
def replay_run(trace: Trace, viewer_role: Role, index_dir: Path | None = None) -> ReplayResult:
    recorded_role = trace.header.role
    if not can_view(viewer_role, recorded_role):
        raise ReplayNotAllowed("this run is not viewable for this role")
    principal = principal_for(viewer_role)
    runtime = ToolRuntime(principal, index_dir=index_dir)
    counters = RunCounters()
    steps: list[ReplayStep] = []
    first_divergent: int | None = None

    for rec in trace.steps:
        if first_divergent is not None:
            steps.append(
                ReplayStep(
                    index=rec.index,
                    badge="not_run",
                    recorded_result_digest=None,
                    why=NOT_RUN_WHY,
                )
            )
            continue
        counters.steps += 1
        calls = rec.decision.tool_calls
        if not calls:
            live = TurnExecution()
        elif rec.policy and all(p.reason == POLICY_SKIPPED for p in rec.policy):
            live = skipped_execution(calls)
        else:
            live = execute_tool_calls(calls, runtime, counters)
        diverged, differing, why = _differences(rec, live) if calls else (False, [], "")
        steps.append(
            ReplayStep(
                index=rec.index,
                badge="diverged" if diverged else "matches_recording",
                decision_note=rec.decision.note,
                tool_calls=calls,
                live_result_digest=_joined(live.digests),
                recorded_result_digest=_joined(rec.result_digests),
                differing_passage_ids=differing,
                why=why,
            )
        )
        if diverged:
            first_divergent = rec.index

    tag = outcome_tag(trace, index_dir)
    if first_divergent is None:
        answer: dict[str, Any] | None = None
        if trace.final_text is not None:
            parsed, _ = _parse_recorded(trace.final_text)
            if parsed is None:
                checked = CheckedAnswer(
                    kept=[],
                    dropped=[],
                    not_found=True,
                    answer_rejected=True,
                    notes=NOT_FOUND_ANSWER,
                )
            else:
                checked = check_answer(parsed, runtime.evidence, principal)
            answer = checked.model_dump(mode="json")
        return ReplayResult(
            run_id=trace.header.run_id,
            viewer_role=viewer_role,
            recorded_role=recorded_role,
            steps=steps,
            diverged=False,
            first_divergent_step=None,
            answer=answer,
            outcome_tag=tag,
        )
    return ReplayResult(
        run_id=trace.header.run_id,
        viewer_role=viewer_role,
        recorded_role=recorded_role,
        steps=steps,
        diverged=True,
        first_divergent_step=first_divergent,
        answer=None,
        recorded_final_not_valid_here=trace.final_text,
        live_checker_verdict=_live_verdict(trace.final_text, runtime.evidence, principal),
        outcome_tag=tag,
    )
