"""ACL checks, fail closed (plan 3.2). Owner: retrieval worker."""

from __future__ import annotations

from collections.abc import Iterable

from citebase.models.docs import Chunk
from citebase.models.search import Principal


class AccessError(RuntimeError):
    """Raised when a candidate outside the principal's groups reaches ranking. Never swallowed."""


def is_visible(principal: Principal, acl: Iterable[str]) -> bool:
    raise NotImplementedError


def assert_visible(principal: Principal, chunks: Iterable[Chunk]) -> None:
    """Raise AccessError if any chunk's acl does not intersect principal.groups."""
    raise NotImplementedError
