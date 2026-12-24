"""Build the Explanation payload for a hit (plan 3.10). Owner: retrieval worker."""

from __future__ import annotations

from citebase.index_store import RoleIndex
from citebase.models.search import Explanation


def explain_hit(index: RoleIndex, query: str, passage_id: str) -> Explanation:
    raise NotImplementedError
