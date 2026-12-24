"""Policy check before every tool call (plan 3.7, AC8, AC12). Owner: agent-core worker."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from citebase.models.agent import PolicyDecision


@dataclass
class RunCounters:
    steps: int = 0
    tool_calls: int = 0
    per_tool: dict[str, int] = field(default_factory=dict)
    invalid_inputs: int = 0


def check_policy(name: str, arguments: dict[str, Any], counters: RunCounters) -> PolicyDecision:
    """Deny: unknown tool, any 'role' key (or role-like key) in arguments, per-tool and total
    call caps. Allowed calls return PolicyDecision(allowed=True, reason='ok')."""
    raise NotImplementedError
