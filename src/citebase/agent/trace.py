"""Trace hashing, saving and loading (plan 3.7, 4, AC16, AC17). Owner: agent-core worker.

Rules this module enforces:

* One canonical JSON form (sorted keys, no spaces) is used for tool-result digests, the
  decisions hash and the prompt hash, so none of them depends on dict order.
* decisions_hash covers the prompt hash, every step's `decision` (the model's own output,
  including raw provider content) and the final text. Beyond the contract in models/agent.py it
  also covers the recording role and the question: the viewability rule trusts the role, and a
  run's answer is only meaningful for its question, so an edit of either must fail the hash.
  Everything else in a trace (digests, title, date, commit, validation and policy lists) is
  environment or loop output and is not covered.
* save_trace scrubs header fields only (the environment fields). It never touches model text:
  if model text contains an environment string, the trace is refused instead of rewritten, because
  rewriting would break the hash and would be an edit of the model's words. Keep the honest
  result or record again.
* load_trace verifies the hash and raises ValueError("trace was edited") on a mismatch.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from citebase.agent.scrub import find_leaks, scrub_text
from citebase.models.agent import Trace, TraceHeader

TRACE_EDITED_MESSAGE = "trace was edited"


def canonical_json(obj: Any, *, ensure_ascii: bool = True) -> str:
    """Sorted keys, compact separators. ensure_ascii=True (the default) also makes the text safe
    to encode for any string, including a lone surrogate in model output."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=ensure_ascii)


def digest12(text: str) -> str:
    """sha1 of the text, first 12 hex characters."""
    return hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()[:12]


def compute_decisions_hash(trace: Trace) -> str:
    """sha1 over (prompt_hash, canonical JSON of every step.decision, final_text), 12 hex."""
    payload = {
        "prompt_hash": trace.header.prompt_hash,
        "role": trace.header.role,
        "question": trace.header.question,
        "decisions": [step.decision.model_dump(mode="json") for step in trace.steps],
        "final_text": trace.final_text,
    }
    return digest12(canonical_json(payload))


def with_hash(trace: Trace) -> Trace:
    """The trace with decisions_hash set from its current content."""
    return trace.model_copy(update={"decisions_hash": compute_decisions_hash(trace)})


_ENVIRONMENT_FIELDS = (
    "run_id",
    "title",
    "question",
    "date",
    "model",
    "driver",
    "prompt_variant",
    "prompt_hash",
    "commit",
    "attempts_note",
)


def _scrub_header(header: TraceHeader) -> TraceHeader:
    return header.model_copy(
        update={name: scrub_text(getattr(header, name)) for name in _ENVIRONMENT_FIELDS}
    )


def _strings(value: Any) -> Iterator[str]:
    """Every string in a JSON-like structure, raw (not JSON-escaped), keys included."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _model_text_leaks(trace: Trace) -> list[str]:
    """Names of the scrub patterns found in the model's own text. Each string is checked as
    it is, so a JSON escape (a backslash before 'n') cannot make a path out of ordinary text."""
    payload = {
        "decisions": [step.decision.model_dump(mode="json") for step in trace.steps],
        "final_text": trace.final_text,
    }
    found: list[str] = []
    for text in _strings(payload):
        for name in find_leaks(text):
            if name not in found:
                found.append(name)
    return found


def save_trace(trace: Trace, path: Path) -> None:
    """Scrub the environment fields of the header, set decisions_hash, write canonical JSON.

    Raises ValueError, writing nothing, if the model's own text contains an environment string
    (home path, user name, key, UUID, foreign email): that text cannot be scrubbed without
    editing what the model said."""
    leaks = _model_text_leaks(trace)
    if leaks:
        raise ValueError(
            "model text contains environment strings (" + ", ".join(leaks) + "); "
            "the trace was not saved, because scrubbing it would edit the model's text"
        )
    clean = trace.model_copy(update={"header": _scrub_header(trace.header)})
    clean = with_hash(clean)
    data = clean.model_dump(mode="json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def load_trace(path: Path) -> Trace:
    """Load and verify decisions_hash; raise ValueError('trace was edited') on mismatch."""
    trace = Trace.model_validate_json(path.read_text(encoding="utf-8"))
    if not trace.decisions_hash or trace.decisions_hash != compute_decisions_hash(trace):
        raise ValueError(TRACE_EDITED_MESSAGE)
    return trace
