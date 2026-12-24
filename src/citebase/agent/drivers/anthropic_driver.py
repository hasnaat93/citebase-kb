"""Anthropic Messages API driver (RULES, plan 3.7, AC14). Owner: drivers worker.

Read first: the claude-api skill files named in RULES (tool-use.md, tool-use-concepts.md,
prompt-caching.md). Manual tool-use loop pieces only; the repo loop owns the loop.
Handles refusal, max_tokens, schema_enforcement_failed, is_error tool results, ALL parallel
results in ONE user message, thinking blocks echoed unchanged (DriverStep.raw_content),
cache_control on system and last tool, no forced tool_choice. Imports `anthropic` lazily inside
the class so importing this module without the SDK does not fail. Contract-tested against a fake
HTTP server; NOT run against the live API (say so in README).
"""

from __future__ import annotations

from citebase.config import DEFAULT_MODEL
from citebase.models.agent import DriverRequest, DriverStep


class AnthropicDriver:
    name = "anthropic"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        base_url: str | None = None,
        api_key: str | None = None,
        max_tokens: int = 4096,
    ) -> None:
        self.model = model
        self._base_url = base_url
        self._api_key = api_key
        self._max_tokens = max_tokens

    def next_step(self, request: DriverRequest) -> DriverStep:
        raise NotImplementedError
