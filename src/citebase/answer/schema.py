"""Final-answer JSON schema and parsing (plan 3.6). Owner: answer-safety worker."""

from __future__ import annotations

from typing import Any

from citebase.models.answer import AnswerDoc


def answer_json_schema() -> dict[str, Any]:
    """JSON Schema of the final answer, for drivers that accept an output schema.
    Constraint keywords unsupported by structured outputs (min/max length etc.) are enforced
    in parse_answer instead."""
    raise NotImplementedError


def parse_answer(text: str) -> AnswerDoc:
    """Parse the model's final text (JSON, possibly fenced) into an AnswerDoc. Raises
    ValueError with a plain message if it is not valid; the loop then does one repair retry."""
    raise NotImplementedError
