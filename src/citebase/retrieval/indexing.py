"""Assemble a RoleIndex from chunks (plan 3.2). Owner: retrieval worker (wave 1).

The one place that turns documents and chunks into a RoleIndex. ingest.build calls it after
parsing and computing relations; tests call it with hand-made chunks (tests/fixtures_index.py).
"""

from __future__ import annotations

from collections.abc import Sequence

from citebase import config
from citebase.config import ROLE_GROUPS, Role, SearchMode, VectorMethod
from citebase.index_store import RoleIndex
from citebase.models.docs import Chunk, DocRecord
from citebase.models.index import FloorParams, Relations, RoleIndexMeta
from citebase.retrieval.bm25 import Bm25Index
from citebase.retrieval.floor import default_floor
from citebase.retrieval.vectors import fit_vectors


def make_role_index(
    role: Role,
    docs: Sequence[DocRecord],
    chunks: Sequence[Chunk],
    relations: Relations | None = None,
    *,
    corpus_digest: str = "",
    vector_method: VectorMethod | None = None,
    vector_dims: int | None = None,
    default_mode: SearchMode | None = None,
    floor: FloorParams | None = None,
) -> RoleIndex:
    """Keep only documents (and their chunks) whose access groups intersect the role's groups,
    THEN fit BM25 statistics and the vectors on that visible set alone. `docs` and `chunks` may
    contain documents the role cannot see: they must not influence anything in the result.
    Defaults come from config (VECTOR_METHOD, LSA_DIMS, DEFAULT_MODE). `relations` must already
    be computed inside the visible set by the caller (or None for none); as a second line of
    defence anything in it that names a document or passage outside the visible set is dropped.

    The result does not depend on the order of `docs` and `chunks` (chunks are sorted by
    doc_id and ordinal). A visible document whose chunks carry a different acl than the document
    raises ValueError: the acl on a chunk is what search checks."""
    groups = ROLE_GROUPS[role]
    visible_docs: dict[str, DocRecord] = {}
    for rec in docs:
        if not groups.isdisjoint(rec.control.access_groups):
            if rec.control.doc_id in visible_docs:
                raise ValueError("duplicate document id")
            visible_docs[rec.control.doc_id] = rec
    visible_chunks = sorted(
        (c for c in chunks if c.doc_id in visible_docs), key=lambda c: (c.doc_id, c.ordinal)
    )
    if not visible_chunks:
        raise ValueError("the role sees no passages")
    for chunk in visible_chunks:
        if set(chunk.acl) != set(visible_docs[chunk.doc_id].control.access_groups):
            raise ValueError("chunk acl differs from its document's access groups")

    method = vector_method or config.VECTOR_METHOD
    vectors = fit_vectors(visible_chunks, method, vector_dims or config.LSA_DIMS)
    meta = RoleIndexMeta(
        role=role,
        groups=tuple(sorted(groups)),
        n_docs=len(visible_docs),
        n_chunks=len(visible_chunks),
        vector_method=method,
        vector_dims=vectors.dims,
        default_mode=default_mode or config.DEFAULT_MODE,
        floor=floor or default_floor(method),
        config_hash=config.config_hash(),
        corpus_digest=corpus_digest,
    )
    return RoleIndex(
        meta=meta,
        docs=dict(sorted(visible_docs.items())),
        chunks=visible_chunks,
        bm25=Bm25Index.build(visible_chunks),
        vectors=vectors,
        relations=_within(relations or Relations(), set(visible_docs), visible_chunks),
    )


def _within(relations: Relations, doc_ids: set[str], chunks: Sequence[Chunk]) -> Relations:
    passage_ids = {c.passage_id for c in chunks}
    return Relations(
        superseded=tuple(
            link
            for link in relations.superseded
            if link.old_doc in doc_ids and link.new_doc in doc_ids
        ),
        conflicts=tuple(
            pair
            for pair in relations.conflicts
            if pair.a_doc in doc_ids
            and pair.b_doc in doc_ids
            and pair.a_passage in passage_ids
            and pair.b_passage in passage_ids
        ),
        outdated_docs=tuple(d for d in relations.outdated_docs if d in doc_ids),
        config_hash=relations.config_hash,
    )
