"""retrieval.search: the one entry point used by tools, API, MCP, evals (plan 3.2, 3.5).

Owner: retrieval worker.

Contract:
  - Loads the index of principal.role (index_store.load_role_index) unless `index` is given.
    Never loads another role's index and never falls back to a global one.
  - Defence in depth: after selecting candidates and BEFORE ranking, assert every candidate's
    acl intersects principal.groups (acl.assert_visible, raises AccessError).
  - Default mode: index.meta.default_mode. Superseded and draft documents are excluded unless
    include_superseded; conflicting and outdated documents stay in and are flagged.
  - Flags come from index.relations and chunk/doc fields. Hits below k are cut; no totals.
  - If the evidence floor fails, return exactly the constant not-found response (see
    models.search.SearchResponse). The query is never echoed.
"""

from __future__ import annotations

from pathlib import Path

from citebase.config import DEFAULT_TOP_K, SearchMode
from citebase.index_store import RoleIndex
from citebase.models.search import Principal, SearchResponse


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
) -> SearchResponse:
    raise NotImplementedError
