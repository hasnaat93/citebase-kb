"""The five read-only tools over retrieval (plan 3.7). Owner: agent-core worker.

ToolRuntime binds a Principal at construction. `role` is never an argument. Inputs are validated
with models.tools.TOOL_INPUTS (extra forbidden, strict). Output text is capped at
config.TOOL_OUTPUT_CHARS and passage text is wrapped as
<passage id="p_.." doc="KB-.." untrusted="true" [suspected_instruction="true"]>...</passage>.
Unknown, forbidden and out-of-pattern ids all return the same not_found output.
The runtime records every passage it returned (evidence) for the checker.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from citebase.answer.checker import Evidence
from citebase.index_store import RoleIndex
from citebase.models.agent import ToolDescriptor
from citebase.models.search import Principal


@dataclass
class ToolResult:
    output: BaseModel | None  # typed output model; None if the input was invalid
    text: str  # JSON text sent back to the model (canonical, capped)
    is_error: bool = False
    error_code: str = ""  # invalid_input | not_found | ...


@dataclass
class ToolRuntime:
    principal: Principal
    index: RoleIndex | None = None
    index_dir: Path | None = None
    evidence: dict[str, Evidence] = field(default_factory=dict)

    def descriptors(self) -> list[ToolDescriptor]:
        """Name, description and JSON Schema (from the input models) of all five tools."""
        raise NotImplementedError

    def call(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """Validate, run, record evidence. Never raises for bad model input: returns is_error."""
        raise NotImplementedError
