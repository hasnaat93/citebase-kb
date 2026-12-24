"""claude-code driver: one headless `claude -p` call per model step (RULES). Owner: drivers worker.

The exact verified command line is in RULES.md. Unset CLAUDECODE for the child, run in an empty
temp dir, read `.structured_output`, pass the prompt by stdin when long, spawn `claude` without a
shell. Schema: {note, tool_calls:[{name(enum), input_json(string)}], final}. Usage and cost come
from the JSON result.
"""

from __future__ import annotations

from citebase.config import DEFAULT_MODEL
from citebase.models.agent import DriverRequest, DriverStep


class ClaudeCodeDriver:
    name = "claude-code"

    def __init__(
        self, model: str = DEFAULT_MODEL, effort: str = "low", max_budget_usd: float = 0.3
    ) -> None:
        self.model = model
        self._effort = effort
        self._budget = max_budget_usd

    def next_step(self, request: DriverRequest) -> DriverStep:
        raise NotImplementedError
