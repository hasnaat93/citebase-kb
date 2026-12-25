"""Answer format and checker results (plan 3.6)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "Citation",
    "AnswerSentence",
    "AnswerDoc",
    "DropReason",
    "DroppedSentence",
    "CheckedAnswer",
    "QuoteSpan",
    "QuoteMatch",
]

DropReason = Literal[
    "invalid_citation",
    "quote_not_found",
    "unsupported_number",
    "low_overlap",
    "stale_source",
    "quoted_instruction",
    "too_many_sentences",
]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Citation(_M):
    passage_id: str
    quote: str


class AnswerSentence(_M):
    text: str
    citations: list[Citation] = Field(min_length=1, max_length=3)


class AnswerDoc(_M):
    """The model's final JSON. Max 8 sentences, 1 to 3 citations each, quote 5 to 60 words
    (limits enforced by answer/schema.py, not by this model, so a bad answer can be parsed
    and then rejected with a reason)."""

    sentences: list[AnswerSentence] = []
    not_in_documents: bool = False
    notes: str = ""


class DroppedSentence(_M):
    text: str
    reason: DropReason
    detail: str = ""  # never mentions whether a hidden document exists


class CheckedAnswer(_M):
    kept: list[AnswerSentence]
    dropped: list[DroppedSentence]
    not_found: bool  # True when nothing was kept: the standard answer is shown
    answer_rejected: bool = False  # model gave sentences, none survived
    notes: str = ""


class QuoteSpan(_M):
    start: int  # offsets into the ORIGINAL passage text
    end: int


class QuoteMatch(_M):
    found: bool
    exact: bool = False  # True if found without normalising
    passage_id: str | None = None
    span: QuoteSpan | None = None
