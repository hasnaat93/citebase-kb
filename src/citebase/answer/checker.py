"""Sentence checker (plan 3.6, AC9, AC10). Owner: answer-safety worker.

Per sentence, in order: (1) every cited passage id was returned to THIS run by a tool and is
visible to the principal (else invalid_citation, same message for forbidden and invented ids);
(2) reduced quote is a substring of the reduced passage; (3) numbers and dates in the sentence
appear in the cited quotes or passage; (4) at least 60 percent of content words appear in the
cited passages; (5) all citations to superseded documents and the sentence does not say so:
stale_source. If nothing is kept the answer becomes the standard not-found answer.
A lexical check is not entailment: a negation can pass (stated in README; measured by the
mutation set).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from citebase.models.answer import AnswerDoc, CheckedAnswer
from citebase.models.docs import Chunk
from citebase.models.search import Principal


@dataclass(frozen=True)
class Evidence:
    """A passage a tool returned to this run, plus what the checker needs to know about it."""

    chunk: Chunk
    doc_title: str
    superseded: bool = False


def check_answer(
    answer: AnswerDoc, evidence: Mapping[str, Evidence], principal: Principal
) -> CheckedAnswer:
    raise NotImplementedError
