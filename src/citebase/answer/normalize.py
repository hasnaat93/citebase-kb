"""Reduced-stream normaliser (plan 3.6). Owner: answer-safety worker.

reduce_text: NFKC, casefold, keep letters and digits only (whitespace, hyphens, soft hyphens,
quotes, dashes, punctuation removed). `offsets[i]` is the index in the ORIGINAL text of reduced
character i, so a match is highlighted in the original. A match that starts or ends mid-word in
the reduced stream is still mapped to original characters.
Known cost (docs/design.md): word boundaries vanish, so '1 0 min' matches '10 min'; mitigated by
the minimum quote length and the number check.
"""

from __future__ import annotations

from dataclasses import dataclass

from citebase.models.answer import QuoteMatch


@dataclass(frozen=True)
class Reduced:
    stream: str
    offsets: list[int]  # len == len(stream); original index of each reduced character


def reduce_text(text: str) -> Reduced:
    raise NotImplementedError


def find_quote(quote: str, passage_text: str, passage_id: str | None = None) -> QuoteMatch:
    """found=True when reduce(quote).stream is a substring of reduce(passage_text).stream;
    exact=True when quote is a plain substring of passage_text; span in original offsets."""
    raise NotImplementedError
