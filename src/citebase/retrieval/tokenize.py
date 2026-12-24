"""Tokenizer (plan 3.5). Owner: retrieval worker. No library.

Lowercase, NFKC, split on non-alphanumerics but keep tokens like '10', '3.5', 'p95'; small
English stopword list; light hand-written stemmer (plural, -ing, -ed). Soft hyphens (U+00AD) are
removed before splitting.
"""

from __future__ import annotations


def tokenize(text: str) -> list[str]:
    """Terms for indexing and querying, stopwords removed, stemmed."""
    raise NotImplementedError


def content_words(text: str) -> list[str]:
    """Distinct content terms of a query (for the 50 percent coverage test in the floor)."""
    raise NotImplementedError
