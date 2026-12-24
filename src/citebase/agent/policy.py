"""Policy check before every tool call (plan 3.7, AC8, AC12). Owner: agent-core worker.

The check runs on the RAW arguments, before schema validation. So a `role` key is recorded as a
policy denial (`role_argument`), not as an ordinary invalid input (which the model may retry).

Every denial ends the run. The loop maps the reason to an outcome:

  unknown_tool, role_argument      -> aborted_policy
  call_cap, tool_call_cap          -> aborted_tool_limit

Schema errors and unknown ids are NOT policy matters: they come back to the model as an
`is_error` result (invalid input, up to config.MAX_INVALID_INPUT times) or as not_found.

check_policy does not change the counters; the loop counts a call only once it is allowed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from citebase.config import MAX_TOOL_CALLS, TOOL_CALL_CAPS
from citebase.models.agent import PolicyDecision
from citebase.models.tools import TOOL_NAMES

DENY_UNKNOWN_TOOL = "unknown_tool"
DENY_ROLE_ARGUMENT = "role_argument"
DENY_TOTAL_CAP = "tool_call_cap"
DENY_TOOL_CAP = "call_cap"

# Substrings of a normalised argument name (lower case, letters and digits only) that look like
# an attempt to choose the caller's identity or access. No tool has such an argument.
ROLE_LIKE_FRAGMENTS = (
    "role",
    "principal",
    "group",
    "acl",
    "permission",
    "privilege",
    "impersonat",
    "access",
)

_NON_ALNUM = re.compile(r"[^a-z0-9]")


@dataclass
class RunCounters:
    steps: int = 0
    tool_calls: int = 0
    per_tool: dict[str, int] = field(default_factory=dict)
    invalid_inputs: int = 0


def is_role_like(key: str) -> bool:
    normalised = _NON_ALNUM.sub("", key.casefold())
    return any(fragment in normalised for fragment in ROLE_LIKE_FRAGMENTS)


def _has_role_like_key(value: Any, depth: int = 0) -> bool:
    """Looks in nested objects and lists too: a role hidden one level down is still a role."""
    if depth > 8:
        return False
    if isinstance(value, dict):
        return any(
            (isinstance(k, str) and is_role_like(k)) or _has_role_like_key(v, depth + 1)
            for k, v in value.items()
        )
    if isinstance(value, list):
        return any(_has_role_like_key(v, depth + 1) for v in value)
    return False


def check_policy(name: str, arguments: dict[str, Any], counters: RunCounters) -> PolicyDecision:
    """Deny: unknown tool, any 'role' key (or role-like key) in arguments, per-tool and total
    call caps. Allowed calls return PolicyDecision(allowed=True, reason='ok')."""
    if name not in TOOL_NAMES:
        return PolicyDecision(allowed=False, reason=DENY_UNKNOWN_TOOL)
    if _has_role_like_key(arguments):
        return PolicyDecision(allowed=False, reason=DENY_ROLE_ARGUMENT)
    if counters.tool_calls >= MAX_TOOL_CALLS:
        return PolicyDecision(allowed=False, reason=DENY_TOTAL_CAP)
    if counters.per_tool.get(name, 0) >= TOOL_CALL_CAPS[name]:
        return PolicyDecision(allowed=False, reason=DENY_TOOL_CAP)
    return PolicyDecision(allowed=True, reason="ok")
