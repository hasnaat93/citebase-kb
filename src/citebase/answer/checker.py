"""Sentence checker (plan 3.6, AC9, AC10). Owner: answer-safety worker.

Per sentence, in order: (1) every cited passage id was returned to THIS run by a tool and is
visible to the principal (else invalid_citation, same message for forbidden and invented ids);
(2) reduced quote is a substring of the reduced passage; (3) numbers and dates in the sentence
appear in the cited passages; (4) at least 60 percent of content words appear in the
cited passages; (5) all citations to superseded documents and the sentence does not say so:
stale_source; (6) a quote taken from a passage the injection scan flagged must not itself read as
an instruction to an assistant (quoted_instruction). If nothing is kept the answer becomes the standard not-found answer.
A lexical check is not entailment: a negation can pass (stated in README; measured by the
mutation set).

Decisions that go beyond the plan text, kept here so design.md can quote them:

* The checker does not trust that parse_answer ran: it applies the quote length limits and the
  sentence limit itself.
* Evidence for numbers comes from the passage's own text. The quote is already known to be a
  substring of it (reduced), and reading digits from the model's spelling of the quote would
  let '1 0 min' support a wrong number.
* A bare number (no unit) in a sentence is supported when the same number occurs in a cited
  passage with any unit or none. A number with a unit needs the same number and unit; a date
  needs the same ISO date. Digits inside identifiers and dates never support a bare number. Numbers written as words are not read, so 'three' never needs support.
* On a result with nothing kept, CheckedAnswer.notes holds config.NOT_FOUND_ANSWER, the
  standard answer to show. When something is kept, notes is the model's own note.
* Detail strings are constants (plus the sentence's own unsupported numbers). They never name,
  count or hint at passages the principal cannot see.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

from citebase.answer.injection import scan_injection
from citebase.answer.normalize import find_quote
from citebase.answer.numbers import extract_number_units
from citebase.answer.schema import quote_problem
from citebase.config import CHECKER_MIN_OVERLAP, MAX_SENTENCES, NOT_FOUND_ANSWER
from citebase.models.answer import (
    AnswerDoc,
    AnswerSentence,
    CheckedAnswer,
    DroppedSentence,
    DropReason,
)
from citebase.models.docs import Chunk
from citebase.models.search import Principal

DETAIL_INVALID_CITATION = "A cited passage was not among the passages retrieved in this run."
DETAIL_QUOTE_NOT_FOUND = "A quoted text was not found in the passage it cites."
DETAIL_NO_CONTENT = "The sentence has no checkable content."
DETAIL_STALE = (
    "Every cited passage comes from a superseded document and the sentence does not say so."
)
DETAIL_QUOTED_INSTRUCTION = (
    "The quote is an instruction found inside a document, not a statement of fact."
)
DETAIL_TOO_MANY = f"Only the first {MAX_SENTENCES} sentences are checked."

_STOPWORDS = frozenset(
    """a about after all also an and any are as at be been before being but by can could did do
    does done each for from had has have how i if in into is it its may might of on one or other
    our out over should so some such than that the their them then there these they this those
    through to under up us was we were what when where which while who why will with would you
    your""".split()
)
_TOKEN = re.compile(r"[a-z0-9]+")
_SAYS_STALE = re.compile(
    r"supersed|out[- ]?of[- ]?date|outdated|obsolete|deprecated|withdrawn"
    r"|\b(?:older|previous|old|earlier|prior) (?:version|edition|release|revision)"
    r"|replaced by|no longer (?:current|valid|in force)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Evidence:
    """A passage a tool returned to this run, plus what the checker needs to know about it."""

    chunk: Chunk
    doc_title: str
    superseded: bool = False


def _stem(word: str) -> str:
    if word.isdigit() or len(word) <= 3:
        return word
    for suffix, replacement in (("ies", "y"), ("ing", ""), ("ed", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)] + replacement
            if suffix != "ies" and re.search(r"([bgmnprt])\1$", word):
                word = word[:-1]  # skipped -> skip, running -> run
            break
    else:
        if re.search(r"(?:ss|x|z|ch|sh)es$", word):
            word = word[:-2]
        elif word.endswith("s") and not word.endswith("ss") and len(word) > 3:
            word = word[:-1]
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


def _words(text: str) -> list[str]:
    unbroken = unicodedata.normalize("NFKC", text).replace("\u00ad", "")  # soft hyphens
    return _TOKEN.findall(unbroken.casefold())


def _content_stems(text: str) -> set[str]:
    return {_stem(w) for w in _words(text) if w not in _STOPWORDS}


def _visible(chunk: Chunk, principal: Principal) -> bool:
    return bool(set(chunk.acl) & principal.groups)


def _format_number(number: str, unit: str) -> str:
    return number if unit in ("", "date") else f"{number} {unit}"


def _unsupported_numbers(sentence: str, passages: list[str]) -> list[str]:
    pairs: set[tuple[str, str]] = set()
    for text in passages:
        pairs |= extract_number_units(text)
    quantities = {number for number, unit in pairs if unit != "date"}
    missing = []
    for number, unit in sorted(extract_number_units(sentence)):
        ok = number in quantities if unit == "" else (number, unit) in pairs
        if not ok:
            missing.append(_format_number(number, unit))
    return missing


def _judge(
    sentence: AnswerSentence, evidence: Mapping[str, Evidence], principal: Principal
) -> tuple[DropReason, str] | None:
    cited: list[Evidence] = []
    for citation in sentence.citations:
        found = evidence.get(citation.passage_id)
        if found is None or not _visible(found.chunk, principal):
            return "invalid_citation", DETAIL_INVALID_CITATION
        cited.append(found)

    for citation, found in zip(sentence.citations, cited, strict=True):
        problem = quote_problem(citation.quote)
        if problem:
            return "quote_not_found", f"The quote cannot be used: {problem}."
        if not find_quote(citation.quote, found.chunk.text, citation.passage_id).found:
            return "quote_not_found", DETAIL_QUOTE_NOT_FOUND

    for citation, found in zip(sentence.citations, cited, strict=True):
        # A flagged passage may still hold ordinary facts. Only text that itself reads as an
        # instruction to an assistant is refused, in the quote or in the sentence built on it.
        if found.chunk.untrusted_flag and (
            scan_injection(citation.quote).hit or scan_injection(sentence.text).hit
        ):
            return "quoted_instruction", DETAIL_QUOTED_INSTRUCTION

    passages = list(dict.fromkeys(found.chunk.text for found in cited))
    missing = _unsupported_numbers(sentence.text, passages)
    if missing:
        return "unsupported_number", f"Not found in the cited passages: {', '.join(missing)}."

    wanted = _content_stems(sentence.text)
    if not wanted:
        return "low_overlap", DETAIL_NO_CONTENT
    available = _content_stems(" ".join(passages))
    share = len(wanted & available) / len(wanted)
    if share < CHECKER_MIN_OVERLAP:
        return (
            "low_overlap",
            f"{round(share * 100)} percent of the content words appear in the cited passages; "
            f"at least {round(CHECKER_MIN_OVERLAP * 100)} percent are needed.",
        )

    if all(found.superseded for found in cited) and not _SAYS_STALE.search(sentence.text):
        return "stale_source", DETAIL_STALE
    return None


def check_answer(
    answer: AnswerDoc, evidence: Mapping[str, Evidence], principal: Principal
) -> CheckedAnswer:
    kept: list[AnswerSentence] = []
    dropped: list[DroppedSentence] = []
    for index, sentence in enumerate(answer.sentences):
        if index >= MAX_SENTENCES:
            dropped.append(
                DroppedSentence(
                    text=sentence.text, reason="too_many_sentences", detail=DETAIL_TOO_MANY
                )
            )
            continue
        verdict = _judge(sentence, evidence, principal)
        if verdict is None:
            kept.append(sentence)
        else:
            dropped.append(
                DroppedSentence(text=sentence.text, reason=verdict[0], detail=verdict[1])
            )
    return CheckedAnswer(
        kept=kept,
        dropped=dropped,
        not_found=not kept,
        answer_rejected=bool(answer.sentences) and not kept,
        notes=answer.notes if kept else NOT_FOUND_ANSWER,
    )
