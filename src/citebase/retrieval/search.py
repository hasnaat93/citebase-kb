"""retrieval.search: the one entry point used by tools, API, MCP, evals (plan 3.2, 3.5).

Owner: retrieval worker.

Contract:
  - Loads the index of principal.role (index_store.load_role_index) unless `index` is given.
    Never loads another role's index and never falls back to a global one. An index that belongs
    to a different role than the principal raises AccessError.
  - Defence in depth: after selecting candidates and BEFORE ranking, assert every chunk's acl
    intersects principal.groups (acl.assert_visible, raises AccessError).
  - Default mode: index.meta.default_mode. Superseded (the role's own relations) and draft
    documents are excluded unless include_superseded (drafts stay out); conflicting and outdated
    documents stay in and are flagged.
  - Flags come from index.relations and chunk/doc fields, and only name documents that are in
    this role's index. No totals anywhere.
  - Hits are the ranked passages among the top RANK_DEPTH whose evidence is at or above the
    floor (retrieval.floor), best first, cut to k. If none is, the response is exactly the
    constant not-found response (models.search.SearchResponse): it depends on the role index,
    the mode and include_superseded, never on the query. The query is never echoed.
  - `strip` is the evidence of the top RANK_DEPTH ranked passages (rank, evidence, above_floor),
    present only when the gate passes.
  - apply_floor=False (evals): hits are the top k ranked passages whether or not they pass, and
    not_found is only True when nothing ranked at all. `floor.passed` still reports the true
    gate result (some top-ranked passage is above the floor), so ranking can be measured
    separately from the gate.
  - Ties: scores are rounded to 6 decimals, then (score desc, passage_id asc).
"""

from __future__ import annotations

import re
from pathlib import Path

from citebase.config import API_MAX_K, DEFAULT_TOP_K, NOT_FOUND_ANSWER, SNIPPET_CHARS, SearchMode
from citebase.index_store import RoleIndex, load_role_index
from citebase.models.docs import Chunk
from citebase.models.index import Flags
from citebase.models.search import (
    FloorInfo,
    Principal,
    SearchHit,
    SearchResponse,
    StripPoint,
)
from citebase.retrieval.acl import AccessError, assert_visible
from citebase.retrieval.explain import explanation_from_signals
from citebase.retrieval.floor import FLOOR_THRESHOLD, evidence_value
from citebase.retrieval.ranking import (
    SCORE_DP,
    candidate_chunks,
    compute_signals,
    judge_ranked,
)

_SPACES = re.compile(r"\s+")


def not_found_response(mode: SearchMode, include_superseded: bool) -> SearchResponse:
    """The constant gate-failing response. Built from nothing but the request settings."""
    return SearchResponse(
        mode=mode,
        hits=(),
        strip=(),
        floor=FloorInfo(threshold=FLOOR_THRESHOLD, passed=False),
        not_found=True,
        note=NOT_FOUND_ANSWER,
        include_superseded=include_superseded,
    )


def snippet_of(text: str, limit: int = SNIPPET_CHARS) -> str:
    flat = _SPACES.sub(" ", text).strip()
    if len(flat) <= limit:
        return flat
    cut = flat[: limit - 1]
    if " " in cut[limit // 2 :]:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip() + "\u2026"


def flags_for(index: RoleIndex, chunk: Chunk) -> Flags:
    """Flags for one passage. Only documents present in this role's index are named."""
    rel = index.relations
    doc = index.docs[chunk.doc_id]
    conflicts = {
        (p.b_doc if p.a_passage == chunk.passage_id else p.a_doc)
        for p in rel.conflicts
        if chunk.passage_id in (p.a_passage, p.b_passage)
    }
    return Flags(
        superseded_by=tuple(
            sorted(
                {
                    link.new_doc
                    for link in rel.superseded
                    if link.old_doc == chunk.doc_id and link.new_doc in index.docs
                }
            )
        ),
        conflicts_with=tuple(sorted(d for d in conflicts if d in index.docs)),
        outdated=chunk.doc_id in rel.outdated_docs,
        untrusted_text=chunk.untrusted_flag,
        owner_missing=not doc.control.owner.strip(),
    )


def search(
    principal: Principal,
    query: str,
    *,
    mode: SearchMode | None = None,
    include_superseded: bool = False,
    k: int = DEFAULT_TOP_K,
    explain: bool = False,
    index: RoleIndex | None = None,
    index_dir: Path | None = None,
    apply_floor: bool = True,
) -> SearchResponse:
    role_index = index if index is not None else load_role_index(principal.role, index_dir)
    if role_index.role != principal.role:
        raise AccessError("index does not belong to the principal's role")
    used_mode: SearchMode = mode or role_index.meta.default_mode
    k = max(1, min(k, API_MAX_K))

    # ACL check on everything the ranking could see, before any scoring.
    assert_visible(principal, role_index.chunks)
    chunks = candidate_chunks(role_index, include_superseded)
    if not chunks:
        return not_found_response(used_mode, include_superseded)

    signals = compute_signals(role_index, query, chunks)
    floor = role_index.meta.floor
    by_id = {c.passage_id: c for c in chunks}
    judged = judge_ranked(floor, signals, by_id, used_mode)
    if not judged:
        return not_found_response(used_mode, include_superseded)

    strip: list[StripPoint] = []
    above: list[str] = []
    for rank, (pid, triple) in enumerate(judged, start=1):
        evidence = evidence_value(floor, *triple)
        ok = evidence >= FLOOR_THRESHOLD
        strip.append(StripPoint(rank=rank, evidence=evidence, above_floor=ok))
        if ok:
            above.append(pid)
    passed = bool(above)
    if apply_floor and not passed:
        return not_found_response(used_mode, include_superseded)

    ranked = [pid for pid, _ in judged]
    listed = above if apply_floor else ranked
    evidence_of = {pt.rank: pt.evidence for pt in strip}
    rank_of = {pid: i + 1 for i, pid in enumerate(ranked)}
    hits: list[SearchHit] = []
    for pid in listed[:k]:
        chunk = by_id[pid]
        doc = role_index.docs[chunk.doc_id].control
        hits.append(
            SearchHit(
                passage_id=pid,
                doc_id=chunk.doc_id,
                title=doc.title,
                version=doc.version,
                page=chunk.page,
                section=" > ".join(chunk.section_path),
                snippet=snippet_of(chunk.text),
                score=round(signals.score(used_mode, pid), SCORE_DP),
                evidence=evidence_of[rank_of[pid]],
                flags=flags_for(role_index, chunk),
                explanation=(
                    explanation_from_signals(role_index, query, signals, pid) if explain else None
                ),
            )
        )
    return SearchResponse(
        mode=used_mode,
        hits=tuple(hits),
        strip=tuple(strip),
        floor=FloorInfo(threshold=FLOOR_THRESHOLD, passed=passed),
        not_found=False,
        note="",
        include_superseded=include_superseded,
    )
