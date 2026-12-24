"""Reduced-stream normaliser (plan 3.6). Owner: answer-safety worker.

reduce_text: NFKC, casefold, keep letters and digits only (whitespace, hyphens, soft hyphens,
quotes, dashes, punctuation removed). `offsets[i]` is the index in the ORIGINAL text of reduced
character i, so a match is highlighted in the original. A match that starts or ends mid-word in
the reduced stream is still mapped to original characters.
Known cost (docs/design.md): word boundaries vanish, so '1 0 min' matches '10 min'. Two things
contain it: the minimum quote length (5 words and 25 reduced characters, enforced by
answer.schema and again by the checker) and the number check, which reads numbers from the
passage's own text and never from the model's quote.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from citebase.models.answer import QuoteMatch, QuoteSpan


@dataclass(frozen=True)
class Reduced:
    stream: str
    offsets: list[int]  # len == len(stream); original index of each reduced character


def _clusters(text: str) -> list[tuple[int, str]]:
    """(original index of the base character, the base character and its combining marks)."""
    out: list[tuple[int, str]] = []
    for i, ch in enumerate(text):
        if out and unicodedata.combining(ch):
            start, cluster = out[-1]
            out[-1] = (start, cluster + ch)
        else:
            out.append((i, ch))
    return out


def reduce_text(text: str) -> Reduced:
    """Reduced stream plus, for each reduced character, the original index it came from.

    A character can expand (a ligature, 'ss' from the German sharp s): every produced
    character points at the same original index. A base letter and its combining marks are
    normalised together, so 'e' + U+0301 and the single character U+00E9 reduce the same.
    """
    chars: list[str] = []
    offsets: list[int] = []
    for start, cluster in _clusters(text):
        folded = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", cluster).casefold())
        for ch in folded:
            if ch.isalnum():
                chars.append(ch)
                offsets.append(start)
    return Reduced("".join(chars), offsets)


def find_quote(quote: str, passage_text: str, passage_id: str | None = None) -> QuoteMatch:
    """found=True when reduce(quote).stream is a substring of reduce(passage_text).stream;
    exact=True when quote is a plain substring of passage_text; span in original offsets.

    A quote with no letters or digits is never found (an empty string is a substring of
    everything). Only the first occurrence is reported.
    """
    wanted = reduce_text(quote).stream
    if not wanted:
        return QuoteMatch(found=False, passage_id=passage_id)
    plain = passage_text.find(quote)
    if plain >= 0:
        return QuoteMatch(
            found=True,
            exact=True,
            passage_id=passage_id,
            span=QuoteSpan(start=plain, end=plain + len(quote)),
        )
    passage = reduce_text(passage_text)
    at = passage.stream.find(wanted)
    if at < 0:
        return QuoteMatch(found=False, passage_id=passage_id)
    start = passage.offsets[at]
    end = passage.offsets[at + len(wanted) - 1] + 1
    while end < len(passage_text) and unicodedata.combining(passage_text[end]):
        end += 1  # keep accents that belong to the last matched letter
    return QuoteMatch(
        found=True, exact=False, passage_id=passage_id, span=QuoteSpan(start=start, end=end)
    )
