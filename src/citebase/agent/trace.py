"""Trace hashing, saving and loading (plan 3.7, 4, AC16). Owner: agent-core worker."""

from __future__ import annotations

from pathlib import Path

from citebase.models.agent import Trace


def compute_decisions_hash(trace: Trace) -> str:
    """sha1 over (prompt_hash, canonical JSON of every step.decision, final_text), 12 hex."""
    raise NotImplementedError


def save_trace(trace: Trace, path: Path) -> None:
    """Scrub environment fields (agent.scrub), set decisions_hash, write canonical JSON."""
    raise NotImplementedError


def load_trace(path: Path) -> Trace:
    """Load and verify decisions_hash; raise ValueError('trace was edited') on mismatch."""
    raise NotImplementedError
