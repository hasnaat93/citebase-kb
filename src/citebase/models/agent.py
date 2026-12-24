"""Loop, driver and trace contracts (plan 3.7, 4, RULES architecture)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from citebase.config import Role

__all__ = [
    "Usage",
    "ToolCall",
    "ToolDescriptor",
    "DriverStep",
    "ToolResultMsg",
    "AssistantTurn",
    "UserTurn",
    "Turn",
    "DriverRequest",
    "PolicyDecision",
    "RunOutcome",
    "TraceStep",
    "TraceHeader",
    "Trace",
    "StepBadge",
    "ReplayStep",
    "ReplayResult",
]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Usage(_M):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0  # notional, from the driver if it reports it


class ToolCall(_M):
    id: str
    name: str
    input: dict[str, Any]  # raw, unvalidated model output; the loop validates it


class ToolDescriptor(_M):
    name: str
    description: str
    input_schema: dict[str, Any]


class DriverStep(_M):
    """What a driver returns for one model step: tool calls OR a final answer (JSON text)."""

    note: str = ""  # short decision summary, never private reasoning
    tool_calls: list[ToolCall] = []
    final: str | None = None
    usage: Usage = Usage()
    stop_reason: str | None = None  # provider value, e.g. end_turn, refusal, max_tokens
    # Provider-native assistant content (thinking blocks etc.) kept so the next request can echo
    # it unchanged. None for replay and claude-code drivers.
    raw_content: list[dict[str, Any]] | None = None


class ToolResultMsg(_M):
    tool_call_id: str
    content: str  # JSON text of the tool output, already capped
    is_error: bool = False


class AssistantTurn(_M):
    kind: Literal["assistant"] = "assistant"
    step: DriverStep


class UserTurn(_M):
    """Either the user question (first turn) or all tool results of one assistant turn
    (parallel calls come back together in ONE user turn)."""

    kind: Literal["user"] = "user"
    text: str | None = None
    tool_results: list[ToolResultMsg] = []


Turn = AssistantTurn | UserTurn


class DriverRequest(_M):
    system: str
    tools: list[ToolDescriptor]
    turns: list[Turn]
    step_index: int
    output_schema: dict[str, Any] | None = None  # JSON schema of the final answer


class PolicyDecision(_M):
    allowed: bool
    reason: str = ""  # machine code: ok, unknown_tool, role_argument, call_cap, step_cap, ...


RunOutcome = Literal[
    "answered",
    "abstained",
    "answer_rejected",
    "aborted_invalid_input",
    "aborted_step_limit",
    "aborted_tool_limit",
    "aborted_timeout",
    "aborted_policy",
    "aborted_refusal",
    "aborted_driver_error",
]


class TraceStep(_M):
    index: int
    decision: DriverStep  # the MODEL's decision: this is what replay returns
    validation: list[str] = []  # per tool call: "ok" or an error code
    policy: list[PolicyDecision] = []
    result_digests: list[str] = []  # sha1 (12 hex) of each tool result JSON, canonical form
    result_passage_ids: list[
        list[str]
    ] = []  # passage ids each result contained, for divergence reports


class TraceHeader(_M):
    run_id: str
    title: str
    role: Role
    question: str
    date: str  # ISO date of the recording
    model: str
    driver: str  # replay | anthropic | claude-code
    prompt_variant: str = "standard"
    prompt_hash: str
    commit: str = ""  # repo commit the recording was made at
    steps: int = 0
    usage: Usage = Usage()
    attempts_note: str = ""  # e.g. "attempt 2 of 3; see evals/results/recording-log.md"


class Trace(_M):
    header: TraceHeader
    steps: list[TraceStep] = []
    final_text: str | None = None  # the model's raw final JSON
    outcome: RunOutcome = "answered"
    # sha1 over (prompt_hash, header role and question, canonical JSON of every step.decision,
    # final_text). Verified on load. Role and question are covered because the replay viewability
    # rule trusts the recorded role (see agent/trace.py).
    decisions_hash: str = ""


StepBadge = Literal["matches_recording", "diverged", "not_run"]


class ReplayStep(_M):
    index: int
    badge: StepBadge
    decision_note: str = ""
    tool_calls: list[ToolCall] = []
    live_result_digest: str | None = None
    recorded_result_digest: str | None = None
    differing_passage_ids: list[str] = []
    why: str = ""  # one plain sentence when diverged or not run


class ReplayResult(_M):
    run_id: str
    viewer_role: Role
    recorded_role: Role
    steps: list[ReplayStep]
    diverged: bool
    first_divergent_step: int | None = None
    # With no divergence: the answer after the checker for the viewing role.
    # With divergence: None. The recorded answer is never put here.
    answer: dict[str, Any] | None = None
    # With divergence: the recorded final text, to be shown greyed and labelled
    # "recorded for a different evidence set, not valid here".
    recorded_final_not_valid_here: str | None = None
    live_checker_verdict: dict[str, Any] | None = None
    outcome_tag: str = ""


_ = Field  # keep import used by future additive fields
