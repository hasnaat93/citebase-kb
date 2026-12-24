"""Assemble a RoleIndex from chunks (plan 3.2). Owner: retrieval worker (wave 1).

The one place that turns documents and chunks into a RoleIndex. ingest.build calls it after
parsing and computing relations; tests call it with hand-made chunks (tests/fixtures_index.py).
"""

from __future__ import annotations

from collections.abc import Sequence

from citebase.config import Role, SearchMode, VectorMethod
from citebase.index_store import RoleIndex
from citebase.models.docs import Chunk, DocRecord
from citebase.models.index import FloorParams, Relations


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
    be computed inside the visible set by the caller (or None for none)."""
    raise NotImplementedError
