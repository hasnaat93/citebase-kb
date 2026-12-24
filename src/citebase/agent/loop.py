"""The agent loop: owned by this repo, model driver swappable (plan 3.7, AC13).

Owner: agent-core worker. run_agent asks the driver for the next step, validates tool input,
runs the policy check, runs the tool, appends ALL results of one assistant turn in ONE user turn,
and repeats with limits: config.MAX_MODEL_STEPS, MAX_TOOL_CALLS, MAX_WALL_SECONDS,
MAX_INVALID_INPUT (third aborts with aborted_invalid_input), TOOL_OUTPUT_CHARS, one repair retry
for an invalid final JSON, then the checker. Everything is appended to the Trace.
Tools, validators, policy and checker run for real under every driver, including replay.
"""

from __future__ import annotations

from dataclasses import dataclass

from citebase.agent.drivers.base import Driver
from citebase.agent.tools import ToolRuntime
from citebase.models.agent import Trace
from citebase.models.answer import CheckedAnswer


@dataclass
class RunResult:
    trace: Trace
    checked: CheckedAnswer | None


def run_agent(
    question: str,
    runtime: ToolRuntime,
    driver: Driver,
    *,
    title: str = "",
    prompt_variant: str = "standard",
    model: str = "",
    max_wall_seconds: float | None = None,
) -> RunResult:
    raise NotImplementedError
