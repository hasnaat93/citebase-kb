"""Tokenizer (plan 3.5). Owner: retrieval worker. No library.

Pipeline: NFKC, lowercase, remove soft hyphens (U+00AD), drop possessive 's and apostrophes,
split on anything that is not a letter or digit, keep a dot between digits ("3.5", "v2.1") and
digits glued to letters ("p95", "10"), drop stopwords, then a light hand-written stemmer.

The stemmer is deliberately small. It only has to map the common forms of one word to one
string on both sides (index and query); the result does not have to be a real word.
Tokens that contain a digit are never stemmed.
"""

from __future__ import annotations

import re
import unicodedata

_SOFT_HYPHEN = "\u00ad"
_TOKEN_RE = re.compile(r"[^\W_]+(?:\.[0-9]+)*")
_POSSESSIVE_RE = re.compile(r"['\u2019]s\b")
_APOSTROPHE_RE = re.compile(r"['\u2019]")
_VOWELS = frozenset("aeiou")

# Function words and question words only. "must", "may", "shall", "not" and "no" stay: they change
# what a rule says.
STOPWORDS: frozenset[str] = frozenset(
    """
    a an the and or but of to in on at for by with from into onto over under about as than then
    is are was were be been being am it its this that these those there their they them he she
    his her we us our you your i me my do does did done can could would should will what which
    who whom whose how when where why while if so such also any each per via during after before
    has have had having
    """.split()
)


def _has_vowel(word: str) -> bool:
    return any(ch in _VOWELS for ch in word)


def _undouble(stem: str) -> str:
    if len(stem) >= 3 and stem[-1] == stem[-2] and stem[-1] not in "lsz" + "aeiou":
        return stem[:-1]
    return stem


def stem(token: str) -> str:
    """Light stemmer: -ies/-ied, plural -s, -ing, -ed, trailing -e, doubled final consonant.
    Tokens that contain a digit are kept as they are. The result is a key, not a word: make,
    makes and making all become "mak"; use, used and using become "us"."""
    if len(token) <= 2 or not token.isalpha():
        return token
    word = token
    if len(word) > 4 and (word.endswith("ies") or word.endswith("ied")):
        return word[:-3] + "y"
    if word.endswith("sses"):
        word = word[:-2]
    elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    for suffix in ("ing", "ed"):
        if len(word) <= 3 or not word.endswith(suffix):
            continue
        if suffix == "ed" and word.endswith("eed"):
            continue  # exceed, need, speed
        rest = word[: -len(suffix)]
        if len(rest) >= 2 and _has_vowel(rest):
            word = rest
            break
    if len(word) >= 3 and word.endswith("e") and not word.endswith("ee"):
        word = word[:-1]
    return _undouble(word)


def normalise_text(text: str) -> str:
    """NFKC, lowercase, soft hyphens removed, apostrophes dropped. Used by both tokenizers."""
    out = unicodedata.normalize("NFKC", text).replace(_SOFT_HYPHEN, "").lower()
    out = _POSSESSIVE_RE.sub("", out)
    return _APOSTROPHE_RE.sub("", out)


def tokenize(text: str) -> list[str]:
    """Terms for indexing and querying, stopwords removed, stemmed. Order and repeats kept."""
    return [stem(tok) for tok in _TOKEN_RE.findall(normalise_text(text)) if tok not in STOPWORDS]


def content_words(text: str) -> list[str]:
    """Distinct content terms of a query, in first-seen order (the floor's coverage test)."""
    return list(dict.fromkeys(tokenize(text)))
