"""Supersession, outdated and conflict candidates, computed per role (plan 3.5, AC11).

Heuristic that proposes candidates for human review, not a classifier. Everything here is
computed from the documents and chunks passed in, which for a role index are that role's visible
set; nothing is read from anywhere else.

Rules, in the order they are applied:

1. Declared pointers. `Superseded by` on the old document and `Supersedes` on the new one both
   make a link (old, new, "declared"). A pointer to a document that is not in the set is ignored,
   so a role that cannot see the successor sees the older document as current.
2. Rule supersession (no threshold). Inside one Family, a document that has no declared pointer and
   is older than another document of the family is marked superseded by the newest one.
   "Older" means: a lower Version when both versions are plain dotted numbers ('1.0', '2024.1'),
   or an earlier Effective from. When the version and the date disagree, or neither can be
   compared, nothing is marked. A draft never replaces a document.
3. Outdated. Effective to is before the as-of date and the document has no successor.
4. Conflict candidates, among chunks of documents that are not superseded:
   * two chunks of different documents;
   * vector cosine >= cosine_min, with vectors fitted by config.RELATIONS_VECTOR_METHOD (never the
     search method, so the bake-off cannot move the numbers the thresholds were tuned on);
   * the two chunks give different values for the same unit: for some unit both sides state a
     value the other does not (10 min against 7 min, two different dates, 180 days against 90
     days). 10 min against 4 h is not a difference, and neither is a number the other chunk also
     states. Numbers without a unit are compared as one unit of their own;
   * at least min_shared_topic_terms non-numeric content words in common;
   * dropped when either text names the other document, by id or by full title: that is the
     look-alike case, where the text already explains the difference.

Thresholds come from config.CONFLICT_COSINE_MIN and config.CONFLICT_MIN_SHARED_TOPIC_TERMS. They
are None until evals/run_relations.py has tuned them on the tuning pairs, and an untuned (None)
value raises, so an untuned detector cannot run by accident.
"""

from __future__ import annotations

import gc
import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from citebase import config
from citebase.answer.normalize import reduce_text
from citebase.answer.numbers import NumUnit, extract_number_units
from citebase.models.docs import Chunk, DocRecord
from citebase.models.index import ConflictPair, DiffValue, Relations, SupersedeLink
from citebase.retrieval.tokenize import tokenize
from citebase.retrieval.vectors import fit_vectors

_VERSION_RE = re.compile(r"^v?(\d+(?:\.\d+)*)$", re.IGNORECASE)
COSINE_DIGITS = 4  # cosines are compared and stored rounded, so a rebuild reports the same value


# ---------------------------------------------------------------------------------- supersession
def parse_version(version: str) -> tuple[int, ...] | None:
    """'2.1' gives (2, 1); None for anything that is not a plain dotted number ('FY25', 'Q2 2025')."""
    match = _VERSION_RE.match(version.strip())
    if match is None:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _compare_age(a: DocRecord, b: DocRecord) -> int:
    """-1 when a is older than b, 1 when newer, 0 when they cannot be told apart or the version
    and the date disagree."""
    votes: set[int] = set()
    va, vb = parse_version(a.control.version), parse_version(b.control.version)
    if va is not None and vb is not None and va != vb:
        votes.add(-1 if va < vb else 1)
    da, db = a.control.effective_from, b.control.effective_from
    if da is not None and db is not None and da != db:
        votes.add(-1 if da < db else 1)
    return votes.pop() if len(votes) == 1 else 0


def _declared_links(docs: Sequence[DocRecord]) -> list[SupersedeLink]:
    ids = {d.control.doc_id for d in docs}
    pairs: set[tuple[str, str]] = set()
    for rec in docs:
        c = rec.control
        for new in c.superseded_by:
            pairs.add((c.doc_id, new))
        for old in c.supersedes:
            pairs.add((old, c.doc_id))
    return [
        SupersedeLink(old_doc=old, new_doc=new, method="declared")
        for old, new in sorted(pairs)
        if old in ids and new in ids and old != new
    ]


def supersession_links(docs: Sequence[DocRecord]) -> tuple[SupersedeLink, ...]:
    """Declared pointers first, then the family rule for documents that have no declared pointer."""
    declared = _declared_links(docs)
    pointed = {link.old_doc for link in declared}
    by_family: dict[str, list[DocRecord]] = defaultdict(list)
    for rec in sorted(docs, key=lambda d: d.control.doc_id):
        by_family[rec.control.family].append(rec)
    rule: list[SupersedeLink] = []
    for members in by_family.values():
        for old in members:
            if old.control.doc_id in pointed:
                continue
            newer = [
                m
                for m in members
                if m.control.status != "draft"
                and m.control.doc_id != old.control.doc_id
                and _compare_age(old, m) < 0
            ]
            if not newer:
                continue
            best = newer[0]  # the newest of the newer ones; ties go to the lowest id
            for cand in newer[1:]:
                if _compare_age(best, cand) < 0:
                    best = cand
            rule.append(
                SupersedeLink(
                    old_doc=old.control.doc_id, new_doc=best.control.doc_id, method="rule"
                )
            )
    return tuple(sorted([*declared, *rule], key=lambda link: (link.old_doc, link.new_doc)))


def outdated_documents(
    docs: Sequence[DocRecord], links: Sequence[SupersedeLink], as_of: str
) -> tuple[str, ...]:
    """Effective to before `as_of` (ISO date) and no successor."""
    limit = date.fromisoformat(as_of)
    replaced = {link.old_doc for link in links}
    return tuple(
        sorted(
            d.control.doc_id
            for d in docs
            if d.control.effective_to is not None
            and d.control.effective_to < limit
            and d.control.doc_id not in replaced
        )
    )


# ---------------------------------------------------------------------------------- conflicts
def topic_terms(text: str) -> frozenset[str]:
    """Content words of a text without anything that carries a digit."""
    return frozenset(t for t in tokenize(text) if not any(ch.isdigit() for ch in t))


def _show(value: str, unit: str) -> str:
    if unit in ("", "date", "time"):
        return value
    if "_per_" in unit:
        base, per = unit.split("_per_", 1)
        return f"{value} {base} per {per}"
    if unit.startswith("per_"):
        return f"{value} per {unit[4:]}"
    return f"{value} {unit}"


def _numeric_key(value: str) -> tuple[float, str]:
    try:
        return (float(value), value)
    except ValueError:
        return (float("inf"), value)  # dates and clock times sort as text


def differing_values(a: set[NumUnit], b: set[NumUnit]) -> tuple[DiffValue, ...]:
    """Pairs of values that disagree: for one unit, a value only `a` states and a value only `b`
    states. Several on either side are paired in sorted order; an unpaired extra is left out."""
    by_a: dict[str, set[str]] = defaultdict(set)
    by_b: dict[str, set[str]] = defaultdict(set)
    for number, unit in a:
        by_a[unit].add(number)
    for number, unit in b:
        by_b[unit].add(number)
    out: list[DiffValue] = []
    for unit in sorted(by_a.keys() & by_b.keys()):
        only_a = sorted(by_a[unit] - by_b[unit], key=_numeric_key)
        only_b = sorted(by_b[unit] - by_a[unit], key=_numeric_key)
        out.extend(
            DiffValue(a=_show(x, unit), b=_show(y, unit))
            for x, y in zip(only_a, only_b, strict=False)
        )
    return tuple(out)


def _id_pattern(doc_id: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w-]){re.escape(doc_id)}(?![\w-])")


@dataclass(frozen=True)
class ConflictCandidate:
    """A pair of chunks (indexes into the chunk list given, a before b in doc id and ordinal)
    that passes every test except the two thresholds. The tuning script grids over cosine and
    shared_terms with these."""

    a: int
    b: int
    cosine: float
    shared_terms: int
    differing: tuple[DiffValue, ...]


def fit_relation_vectors(chunks: Sequence[Chunk]) -> np.ndarray:
    """Row-normalised chunk vectors fitted on exactly these chunks with the relations method.
    For ngram this is dense float32 (chunks x HASH_BUCKETS, about 50 MB at 400 chunks): call
    compute_relations with it, then delete it and collect."""
    index = fit_vectors(chunks, config.RELATIONS_VECTOR_METHOD, config.LSA_DIMS)
    matrix = index.chunk_matrix()
    del index
    gc.collect()
    return matrix


def conflict_candidates(
    docs: Sequence[DocRecord],
    chunks: Sequence[Chunk],
    vectors: np.ndarray,
    links: Sequence[SupersedeLink],
    *,
    min_cosine: float = 0.0,
    drop_named: bool = True,
) -> list[ConflictCandidate]:
    """Every pair that passes the structural tests with cosine >= min_cosine, sorted by (doc, doc,
    ordinal, ordinal). `links` decide which documents are superseded: their chunks are left out.
    drop_named=False keeps pairs where one text names the other document (the tuning report uses
    it to show what the look-alike rule removes)."""
    if vectors.ndim != 2 or vectors.shape[0] != len(chunks):
        raise ValueError("vectors must have one row per chunk, in the same order")
    titles = {d.control.doc_id: reduce_text(d.control.title).stream for d in docs}
    unknown = {c.doc_id for c in chunks} - set(titles)
    if unknown:
        raise ValueError(f"chunks of unknown documents: {sorted(unknown)}")
    replaced = {link.old_doc for link in links}
    eligible = [i for i, c in enumerate(chunks) if c.doc_id not in replaced]
    if len(eligible) < 2:
        return []
    full = vectors @ vectors.T  # chunks x chunks; no second copy of a dense vector matrix
    gram = full[np.ix_(eligible, eligible)].astype(np.float64)
    del full
    rows, cols = np.nonzero(np.triu(np.round(gram, COSINE_DIGITS) >= min_cosine, k=1))

    nums = {i: extract_number_units(chunks[i].text) for i in eligible}
    terms = {i: topic_terms(chunks[i].text) for i in eligible}
    reduced = {i: reduce_text(chunks[i].text).stream for i in eligible}
    id_re = {doc_id: _id_pattern(doc_id) for doc_id in titles}
    names_cache: dict[tuple[int, str], bool] = {}

    def names(i: int, other_doc: str) -> bool:
        key = (i, other_doc)
        if key not in names_cache:
            title = titles[other_doc]
            names_cache[key] = bool(
                id_re[other_doc].search(chunks[i].text) or (title and title in reduced[i])
            )
        return names_cache[key]

    found: list[ConflictCandidate] = []
    for r, c in zip(rows.tolist(), cols.tolist(), strict=True):
        i, j = eligible[r], eligible[c]
        di, dj = chunks[i].doc_id, chunks[j].doc_id
        if di == dj:
            continue
        first, second = (i, j) if (di, chunks[i].ordinal) <= (dj, chunks[j].ordinal) else (j, i)
        diff = differing_values(nums[first], nums[second])
        if not diff or (drop_named and (names(i, dj) or names(j, di))):
            continue
        found.append(
            ConflictCandidate(
                a=first,
                b=second,
                cosine=round(float(gram[r, c]), COSINE_DIGITS),
                shared_terms=len(terms[i] & terms[j]),
                differing=diff,
            )
        )
    found.sort(
        key=lambda f: (
            chunks[f.a].doc_id,
            chunks[f.b].doc_id,
            chunks[f.a].ordinal,
            chunks[f.b].ordinal,
        )
    )
    return found


def _config_hash(cosine_min: float, shared: int, as_of: str) -> str:
    """The pinned hash when the values are the configured ones; a labelled hash otherwise (tests
    and the tuning grid call with their own values and must not claim the pinned one)."""
    if (
        cosine_min == config.CONFLICT_COSINE_MIN
        and shared == config.CONFLICT_MIN_SHARED_TOPIC_TERMS
        and as_of == config.AS_OF_DATE
    ):
        return config.relations_config_hash()
    blob = json.dumps(
        [config.RELATIONS_VECTOR_METHOD, cosine_min, shared, as_of, config.CHUNK_WORDS]
    )
    return "custom-" + hashlib.sha1(blob.encode()).hexdigest()[:12]


def compute_relations(
    docs: Sequence[DocRecord],
    chunks: Sequence[Chunk],
    vectors: np.ndarray,
    *,
    cosine_min: float | None = None,
    min_shared_topic_terms: int | None = None,
    as_of: str | None = None,
) -> Relations:
    """Supersession links, outdated documents and conflict pairs for exactly these documents and
    chunks. `vectors` has one row per chunk, same order, built with
    config.RELATIONS_VECTOR_METHOD (see fit_relation_vectors). Thresholds default to the
    configured ones; None there means untuned and raises."""
    cos = config.CONFLICT_COSINE_MIN if cosine_min is None else cosine_min
    shared = (
        config.CONFLICT_MIN_SHARED_TOPIC_TERMS
        if min_shared_topic_terms is None
        else min_shared_topic_terms
    )
    if cos is None or shared is None:
        raise ValueError(
            "conflict thresholds are untuned: run `python evals/run_relations.py --tune` "
            "or pass cosine_min and min_shared_topic_terms"
        )
    day = config.AS_OF_DATE if as_of is None else as_of
    ids = [d.control.doc_id for d in docs]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate document id")

    links = supersession_links(docs)
    candidates = conflict_candidates(docs, chunks, vectors, links, min_cosine=cos)
    pairs = [
        ConflictPair(
            a_passage=chunks[f.a].passage_id,
            b_passage=chunks[f.b].passage_id,
            a_doc=chunks[f.a].doc_id,
            b_doc=chunks[f.b].doc_id,
            cosine=f.cosine,
            differing=f.differing,
        )
        for f in candidates
        if f.shared_terms >= shared
    ]
    return Relations(
        superseded=links,
        conflicts=tuple(pairs),
        outdated_docs=outdated_documents(docs, links, day),
        config_hash=_config_hash(cos, shared, day),
    )
