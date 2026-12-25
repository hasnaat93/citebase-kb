"""What is stored in data/index/<role>/ besides the BM25 and vector data."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from citebase.config import Role, SearchMode, VectorMethod

__all__ = [
    "Flags",
    "SupersedeLink",
    "DiffValue",
    "ConflictPair",
    "Relations",
    "FloorParams",
    "RoleIndexMeta",
]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Flags(_M):
    """Per-result flags. Computed inside the role's visible set only."""

    superseded_by: tuple[str, ...] = ()
    conflicts_with: tuple[str, ...] = ()  # doc ids
    outdated: bool = False
    untrusted_text: bool = False
    owner_missing: bool = False


class SupersedeLink(_M):
    old_doc: str
    new_doc: str
    method: Literal["declared", "rule"]  # rule = same family, higher version or later date


class DiffValue(_M):
    a: str  # e.g. "10 min"
    b: str  # e.g. "7 min"


class ConflictPair(_M):
    a_passage: str
    b_passage: str
    a_doc: str
    b_doc: str
    cosine: float
    differing: tuple[DiffValue, ...]


class Relations(_M):
    superseded: tuple[SupersedeLink, ...] = ()
    conflicts: tuple[ConflictPair, ...] = ()
    outdated_docs: tuple[str, ...] = ()
    config_hash: str = ""


class FloorParams(_M):
    """Evidence floor: the same numbers in every role's index, calibrated once on the dev split
    (see retrieval/floor.py for the rule). min_relative_bm25 is a share of the best BM25 score the
    query's terms allow, between 0 and 1."""

    min_relative_bm25: float = 0.0
    min_cosine: float = 0.0
    min_coverage: float = 0.5
    min_semantic_relative: float = 0.0  # relative bm25 a passage needs before its cosine counts
    calibrated: bool = False  # False until the bake-off step calibrates it


class RoleIndexMeta(_M):
    schema_version: int = 1
    role: Role
    groups: tuple[str, ...]
    n_docs: int
    n_chunks: int
    vector_method: VectorMethod
    vector_dims: int
    default_mode: SearchMode = "hybrid"
    floor: FloorParams = FloorParams()
    config_hash: str
    corpus_digest: str  # sha1 over the visible files' bytes in sorted name order
