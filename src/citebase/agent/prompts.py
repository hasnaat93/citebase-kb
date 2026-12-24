"""System prompt variants (plan 3.7, 4). Owner: agent-core worker.

PROMPTS["standard"] and PROMPTS["permissive"] (adds 'you may add helpful context from general
knowledge', used only for run R4 as a checker test). prompt_hash() is sha1 (12 hex) over the
system text plus the tool descriptors' canonical JSON; it goes into every trace.
Never mention documents that could not be retrieved; use the phrase config.NOT_FOUND_PHRASE.
"""

from __future__ import annotations

from citebase.models.agent import ToolDescriptor

PROMPTS: dict[str, str] = {}


def system_prompt(variant: str = "standard") -> str:
    raise NotImplementedError


def prompt_hash(variant: str, tools: list[ToolDescriptor]) -> str:
    raise NotImplementedError
