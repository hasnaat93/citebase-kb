"""Sentence checker (AC9, AC10).

Per sentence, in order: (1) every cited passage id was returned to THIS run by a tool and is
visible to the principal (else invalid_citation, same message for forbidden and invented ids);
(2) reduced quote is a substring of the reduced passage; (3) numbers and dates in the sentence
appear in the cited passages, numbers written as words before a unit included; (4) enough of the
sentence's content words appear in the cited passages (CHECKER_MIN_OVERLAP) AND in the quotes
(CHECKER_MIN_QUOTE_OVERLAP); (5) all citations to superseded documents and the sentence does not say so:
stale_source; (6) a quote taken from a passage the injection scan flagged must not itself read as
an instruction to an assistant (quoted_instruction). If nothing is kept the answer becomes the
standard not-found answer. A lexical check is not entailment: a negation, one swapped noun or a
reversed subject can pass (stated in README; measured by the mutation set, class by class).

Decisions that are not obvious from the rules above:

* The checker does not trust that parse_answer ran: it applies the quote length limits and the
  sentence limit itself.
* Evidence for numbers comes from the passage's own text. The quote is already known to be a
  substring of it (reduced), and reading digits from the model's spelling of the quote would
  let '1 0 min' support a wrong number.
* A bare number (no unit) in a sentence is supported when the same number occurs in a cited
  passage with any unit or none. A number with a unit needs the same number and unit; a date
  needs the same ISO date. Digits inside identifiers and dates never support a bare number.
  A number word is read only before a unit ('twenty minutes', 'half an hour'); a bare 'three' is
  an ordinary word and is compared as one.
* The word comparison (step 4) works on text where dates, times and quantities are already
  judged by step 3: digits are not words, a number word before a unit is a digit, and a unit word
  is written in its normalised form ('minutes' and 'min' are one word). The words of the cited
  documents' titles count as supported, because a sentence names the document it comes from, and
  so do the words that say a source is out of date (they are judged by step 5). Words that are
  in neither the quotes nor the passages are what a sentence adds on its own.
* On a result with nothing kept, CheckedAnswer.notes holds config.NOT_FOUND_ANSWER, the
  standard answer to show. When something is kept, notes is the model's own note after
  `screen_notes`: the note is free text that no sentence rule covers, so it is cut to
  MAX_NOTES_CHARS and dropped whole when the injection scan flags it. It is still unchecked
  against the documents, and the screens that show it say so.
* Detail strings are constants (plus the sentence's own unsupported numbers). They never name,
  count or hint at passages the principal cannot see.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from citebase.answer.injection import scan_injection
from citebase.answer.normalize import find_quote
from citebase.answer.numbers import extract_number_units, normalise_quantities
from citebase.answer.schema import quote_problem
from citebase.config import (
    CHECKER_MIN_OVERLAP,
    CHECKER_MIN_QUOTE_OVERLAP,
    MAX_NOTES_CHARS,
    MAX_SENTENCES,
    NOT_FOUND_ANSWER,
)
from citebase.models.answer import (
    AnswerDoc,
    AnswerSentence,
    CheckedAnswer,
    DroppedSentence,
    DropReason,
)
from citebase.models.docs import Chunk
from citebase.models.search import Principal
from citebase.retrieval.acl import is_visible
from citebase.retrieval.tokenize import tokenize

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

_SAYS_STALE = re.compile(
    r"supersed|out[- ]?of[- ]?date|outdated|obsolete|deprecated|withdrawn"
    r"|\b(?:older|previous|old|earlier|prior) (?:version|edition|release|revision)"
    r"|replaced by|no longer (?:current|valid|in force)",
    re.IGNORECASE,
)


# Whole words that say a source is out of date; step 5 judges them, so step 4 does not count them.
_STALE_WORDS = re.compile(
    r"\w*(?:supersed|outdated|obsolete|deprecated|withdrawn)\w*", re.IGNORECASE
)


@dataclass(frozen=True)
class Evidence:
    """A passage a tool returned to this run, plus what the checker needs to know about it."""

    chunk: Chunk
    doc_title: str
    superseded: bool = False


def _content_stems(text: str) -> set[str]:
    """The retrieval tokenizer's terms (stopwords out, stemmed) of the text with quantities
    judged elsewhere taken out (see the module docstring): one definition for the sentence, the
    quotes and the passages."""
    return {
        term
        for term in tokenize(
            normalise_quantities(_SAYS_STALE.sub(" ", _STALE_WORDS.sub(" ", text)))
        )
        if not any(ch.isdigit() for ch in term)
    }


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
        if found is None or not is_visible(principal, found.chunk.acl):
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
    titles = _content_stems(" ".join(dict.fromkeys(found.doc_title for found in cited)))
    available = _content_stems(" ".join(passages)) | titles
    share = len(wanted & available) / len(wanted)
    if share < CHECKER_MIN_OVERLAP:
        return (
            "low_overlap",
            f"{round(share * 100)} percent of the content words appear in the cited passages; "
            f"at least {round(CHECKER_MIN_OVERLAP * 100)} percent are needed.",
        )
    quoted = _content_stems(" ".join(c.quote for c in sentence.citations)) | titles
    quote_share = len(wanted & quoted) / len(wanted)
    if quote_share < CHECKER_MIN_QUOTE_OVERLAP:
        return (
            "low_overlap",
            f"{round(quote_share * 100)} percent of the content words appear in the quoted text; "
            f"at least {round(CHECKER_MIN_QUOTE_OVERLAP * 100)} percent are needed.",
        )

    if all(found.superseded for found in cited) and not _SAYS_STALE.search(sentence.text):
        return "stale_source", DETAIL_STALE
    return None


def screen_notes(notes: str) -> str:
    """The model's free-text note, made safe to show: empty if the injection scan flags it,
    otherwise at most MAX_NOTES_CHARS characters (cut at a word, with an ellipsis)."""
    notes = notes.strip()
    if scan_injection(notes).hit:
        return ""
    if len(notes) <= MAX_NOTES_CHARS:
        return notes
    cut = notes[: MAX_NOTES_CHARS - 1]
    if " " in cut and not notes[MAX_NOTES_CHARS - 1].isspace():
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip() + "\u2026"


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
        notes=screen_notes(answer.notes) if kept else NOT_FOUND_ANSWER,
    )
