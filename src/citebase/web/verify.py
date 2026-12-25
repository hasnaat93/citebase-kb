"""The Check-a-quote logic of POST /api/verify, kept apart from the routes.

`verify_quote` answers over one role's passages: found exactly, found after normalising
whitespace, punctuation and case (the answer checker's own rule), or not found with the nearest
passage, the longest run of words they share and the likely reason. The per-role word tables
are built once per loaded index (`VerifyCorpus.build`).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

from citebase.answer.normalize import find_quote, reduce_text
from citebase.config import QUOTE_MIN_REDUCED_CHARS, QUOTE_MIN_WORDS
from citebase.index_store import RoleIndex
from citebase.models.docs import Chunk
from citebase.models.tools import VerifyQuoteOutput
from citebase.web.models import VerifyDetail

_MAX_QUOTE_WORDS_SCANNED = 300
_MIN_NEAREST_RUN = 2  # words a passage must share with the quote to be called "nearest"

_ASCII_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_WORD = re.compile(r"[^\W_]+")


def reduced_stream(text: str) -> str:
    """answer.normalize.reduce_text(text).stream, with a fast path for ASCII text (lower-casing
    and dropping everything but a-z and 0-9 is exactly what the full function does there)."""
    if text.isascii():
        return _ASCII_NON_ALNUM.sub("", text.lower())
    return reduce_text(text).stream


@dataclass(frozen=True)
class _Word:
    norm: str
    start: int  # offsets into the original text
    end: int


def _words(text: str) -> list[_Word]:
    return [
        _Word(unicodedata.normalize("NFKC", m.group()).casefold(), m.start(), m.end())
        for m in _WORD.finditer(text)
    ]


def _has_digit(token: str) -> bool:
    return any(ch.isdigit() for ch in token)


@dataclass
class _PassageWords:
    stream: str
    words: list[_Word]
    positions: dict[str, list[int]]
    numbers: frozenset[str]


@dataclass
class VerifyCorpus:
    """Per-role-index data for the quote checker, built once per loaded index."""

    index: RoleIndex
    passages: dict[str, _PassageWords] = field(default_factory=dict)

    @classmethod
    def build(cls, index: RoleIndex) -> VerifyCorpus:
        out: dict[str, _PassageWords] = {}
        for chunk in index.chunks:
            words = _words(chunk.text)
            positions: dict[str, list[int]] = {}
            for i, w in enumerate(words):
                positions.setdefault(w.norm, []).append(i)
            out[chunk.passage_id] = _PassageWords(
                stream=reduced_stream(chunk.text),
                words=words,
                positions=positions,
                numbers=frozenset(w.norm for w in words if _has_digit(w.norm)),
            )
        return cls(index, out)


def longest_common_run(
    quote_words: list[str], positions: dict[str, list[int]]
) -> tuple[int, int, int]:
    """Longest run of consecutive words shared by the quote and one passage: (length, index of
    the run's last word in the quote, index of its last word in the passage). Sparse dynamic
    programme: only word pairs that are equal are visited. Length 0 means nothing is shared."""
    best = (0, -1, -1)
    previous: dict[int, int] = {}
    for qi, word in enumerate(quote_words):
        current: dict[int, int] = {}
        for pj in positions.get(word, ()):
            length = previous.get(pj - 1, 0) + 1
            current[pj] = length
            if length > best[0]:
                best = (length, qi, pj)
        previous = current
    return best


def quote_too_short(quote: str) -> bool:
    return (
        len(quote.split()) < QUOTE_MIN_WORDS or len(reduced_stream(quote)) < QUOTE_MIN_REDUCED_CHARS
    )


def verify_quote(corpus: VerifyCorpus, quote: str, passage_id: str | None) -> VerifyDetail | None:
    """The Check-a-quote result over one role's passages. None means that `passage_id` is not in
    this role's index (the route answers it exactly like an unknown id)."""
    idx = corpus.index
    given: Chunk | None = None
    if passage_id is not None:
        given = idx.chunk_by_id.get(passage_id)
        if given is None:
            return None
    wanted = reduced_stream(quote)

    holder: Chunk | None = None
    if wanted:
        if given is not None and wanted in corpus.passages[given.passage_id].stream:
            holder = given
        else:
            holder = next(
                (c for c in idx.chunks if wanted in corpus.passages[c.passage_id].stream), None
            )

    if holder is not None and (given is None or holder is given):
        match = find_quote(quote, holder.text, holder.passage_id)
        if match.found and match.span is not None:
            return VerifyDetail(
                verdict="found_exact" if match.exact else "found_normalised",
                match=VerifyQuoteOutput(
                    found=True,
                    passage_id=holder.passage_id,
                    doc_id=holder.doc_id,
                    page=holder.page,
                    section=" > ".join(holder.section_path),
                ),
                passage_text=holder.text,
                span_start=match.span.start,
                span_end=match.span.end,
            )
        holder = None  # the fast stream and the exact finder disagreed: report not found

    quote_words = _words(quote)[:_MAX_QUOTE_WORDS_SCANNED]
    norms = [w.norm for w in quote_words]
    nearest: Chunk | None = None
    best = (0, -1, -1)
    if holder is not None:  # the text is in a different visible passage than the one cited
        nearest = holder
        best = longest_common_run(norms, corpus.passages[holder.passage_id].positions)
    else:
        for chunk in idx.chunks:
            run = longest_common_run(norms, corpus.passages[chunk.passage_id].positions)
            if run[0] > best[0]:
                best, nearest = run, chunk
        if best[0] < _MIN_NEAREST_RUN:
            nearest = None
    detail = VerifyDetail(verdict="not_found", match=VerifyQuoteOutput(found=False))
    if nearest is None:
        return detail

    passage = corpus.passages[nearest.passage_id]
    length, q_end, p_end = best
    reason: Literal["altered_word", "number_mismatch", "different_passage"]
    if holder is not None:
        reason = "different_passage"
    elif {n for n in norms if _has_digit(n)} - passage.numbers:
        reason = "number_mismatch"
    else:
        reason = "altered_word"
    update: dict[str, object] = {
        "nearest_passage_id": nearest.passage_id,
        "nearest_reason": reason,
        "passage_text": nearest.text,
    }
    if length:
        q_first, p_first = q_end - length + 1, p_end - length + 1
        update["longest_shared_run"] = quote[quote_words[q_first].start : quote_words[q_end].end]
        update["span_start"] = passage.words[p_first].start
        update["span_end"] = passage.words[p_end].end
    return detail.model_copy(update=update)
