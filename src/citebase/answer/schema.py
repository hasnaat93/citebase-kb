"""Final-answer JSON schema and parsing (plan 3.6). Owner: answer-safety worker.

The model's final text is JSON:
{"sentences": [{"text": str, "citations": [{"passage_id": str, "quote": str}]}],
 "not_in_documents": bool, "notes": str}.
Limits (config.py): at most 8 sentences, 1 to 3 citations each, a quote of 5 to 60 words, at
least 25 reduced characters and at most 400 characters. They are enforced in parse_answer, not
in the JSON schema, because structured outputs do not support length keywords.
"""

from __future__ import annotations

import json
import re
from typing import Any

from citebase.answer.normalize import reduce_text
from citebase.config import (
    MAX_CITATIONS_PER_SENTENCE,
    MAX_SENTENCES,
    QUOTE_MAX_CHARS,
    QUOTE_MAX_WORDS,
    QUOTE_MIN_REDUCED_CHARS,
    QUOTE_MIN_WORDS,
)
from citebase.models.answer import AnswerDoc

_FENCE = re.compile(r"\A```[A-Za-z0-9_-]*[ \t]*\r?\n(?P<body>.*?)\r?\n?```\Z", re.DOTALL)
_TOP_KEYS = {"sentences", "not_in_documents", "notes"}


def answer_json_schema() -> dict[str, Any]:
    """JSON Schema of the final answer, for drivers that accept an output schema.
    Constraint keywords unsupported by structured outputs (min/max length etc.) are enforced
    in parse_answer instead."""
    citation = {
        "type": "object",
        "properties": {"passage_id": {"type": "string"}, "quote": {"type": "string"}},
        "required": ["passage_id", "quote"],
        "additionalProperties": False,
    }
    sentence = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "citations": {"type": "array", "items": citation},
        },
        "required": ["text", "citations"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "sentences": {"type": "array", "items": sentence},
            "not_in_documents": {"type": "boolean"},
            "notes": {"type": "string"},
        },
        "required": ["sentences", "not_in_documents", "notes"],
        "additionalProperties": False,
    }


def quote_problem(quote: str) -> str | None:
    """Why a quote breaks the length limits, or None. Shared with the checker."""
    words = len(quote.split())
    if words < QUOTE_MIN_WORDS or words > QUOTE_MAX_WORDS:
        return f"a quote must be {QUOTE_MIN_WORDS} to {QUOTE_MAX_WORDS} words, this one has {words}"
    if len(quote) > QUOTE_MAX_CHARS:
        return f"a quote must be at most {QUOTE_MAX_CHARS} characters, this one has {len(quote)}"
    reduced = len(reduce_text(quote).stream)
    if reduced < QUOTE_MIN_REDUCED_CHARS:
        return (
            f"a quote must hold at least {QUOTE_MIN_REDUCED_CHARS} letters and digits, "
            f"this one has {reduced}"
        )
    return None


def _load(text: str) -> Any:
    body = text.strip()
    fenced = _FENCE.match(body)
    if fenced:
        body = fenced.group("body").strip()
    try:
        return json.loads(body)
    except ValueError:
        raise ValueError("the answer is not valid JSON") from None


def _require_str(value: Any, where: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{where} must be a string")
    return value


def parse_answer(text: str) -> AnswerDoc:
    """Parse the model's final text (JSON, possibly fenced) into an AnswerDoc. Raises
    ValueError with a plain message if it is not valid; the loop then does one repair retry."""
    data = _load(text)
    if not isinstance(data, dict):
        raise ValueError("the answer must be a JSON object")
    extra = sorted(set(data) - _TOP_KEYS)
    if extra:
        raise ValueError(f"unknown key in the answer: {extra[0]}")
    sentences = data.get("sentences", [])
    if not isinstance(sentences, list):
        raise ValueError("sentences must be a list")
    if len(sentences) > MAX_SENTENCES:
        raise ValueError(f"at most {MAX_SENTENCES} sentences are allowed, got {len(sentences)}")
    not_in_documents = data.get("not_in_documents", False)
    if not isinstance(not_in_documents, bool):
        raise ValueError("not_in_documents must be true or false")
    notes = _require_str(data.get("notes", ""), "notes")
    if not sentences and not not_in_documents:
        raise ValueError("give at least one sentence, or set not_in_documents to true")
    if sentences and not_in_documents:
        raise ValueError("not_in_documents is true, but sentences were given")

    for number, sentence in enumerate(sentences, start=1):
        where = f"sentence {number}"
        if not isinstance(sentence, dict):
            raise ValueError(f"{where} must be an object")
        unknown = sorted(set(sentence) - {"text", "citations"})
        if unknown:
            raise ValueError(f"{where}: unknown key {unknown[0]}")
        if not _require_str(sentence.get("text"), f"{where}: text").strip():
            raise ValueError(f"{where}: text is empty")
        citations = sentence.get("citations")
        if not isinstance(citations, list):
            raise ValueError(f"{where}: citations must be a list")
        if not 1 <= len(citations) <= MAX_CITATIONS_PER_SENTENCE:
            raise ValueError(
                f"{where}: give 1 to {MAX_CITATIONS_PER_SENTENCE} citations, got {len(citations)}"
            )
        for c_number, citation in enumerate(citations, start=1):
            c_where = f"{where}, citation {c_number}"
            if not isinstance(citation, dict):
                raise ValueError(f"{c_where} must be an object")
            unknown = sorted(set(citation) - {"passage_id", "quote"})
            if unknown:
                raise ValueError(f"{c_where}: unknown key {unknown[0]}")
            _require_str(citation.get("passage_id"), f"{c_where}: passage_id")
            problem = quote_problem(_require_str(citation.get("quote"), f"{c_where}: quote"))
            if problem:
                raise ValueError(f"{c_where}: {problem}")
    return AnswerDoc.model_validate(
        {"sentences": sentences, "not_in_documents": not_in_documents, "notes": notes}
    )
