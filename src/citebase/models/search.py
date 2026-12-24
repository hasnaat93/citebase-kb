"""Search request and response (plan 3.5, 3.10, 5)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from citebase.config import ROLE_GROUPS, Group, Role, SearchMode
from citebase.models.index import Flags

__all__ = [
    "Principal",
    "principal_for",
    "TermContribution",
    "VectorDetail",
    "FusionDetail",
    "Explanation",
    "SearchHit",
    "StripPoint",
    "FloorInfo",
    "SearchResponse",
]


class Principal(BaseModel):
    """Trusted caller identity passed to retrieval. Never built from model or visitor text
    except through principal_for() with an allow-listed role name."""

    model_config = ConfigDict(frozen=True)
    role: Role
    groups: frozenset[Group]


def principal_for(role: str) -> Principal:
    if role not in ROLE_GROUPS:
        raise ValueError("unknown role")
    r: Role = role
    return Principal(role=r, groups=ROLE_GROUPS[r])


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TermContribution(_M):
    term: str
    idf: float
    tf: int
    contribution: float


class VectorDetail(_M):
    method: str  # "lsa" | "ngram"
    cosine: float
    rank: int | None = None


class FusionDetail(_M):
    bm25_rank: int | None = None
    vector_rank: int | None = None
    rrf_terms: tuple[float, ...] = ()
    rrf_k: int = 60
    score: float = 0.0


class Explanation(_M):
    bm25_terms: tuple[TermContribution, ...] = ()
    bm25_score: float = 0.0
    vector: VectorDetail | None = None
    fusion: FusionDetail | None = None


class SearchHit(_M):
    passage_id: str
    doc_id: str
    title: str
    version: str
    page: int | None = None
    section: str = ""  # section path joined with " > "
    snippet: str  # at most SNIPPET_CHARS
    score: float  # ranking score in the mode used
    evidence: float  # the quantity the floor judges, same unit as FloorInfo.threshold
    flags: Flags = Flags()
    explanation: Explanation | None = None


class StripPoint(_M):
    rank: int
    evidence: float
    above_floor: bool


class FloorInfo(_M):
    threshold: float  # evidence units; drawn as the dashed "floor" line
    passed: bool


class SearchResponse(_M):
    """Invariant (AC6a): a response that fails the evidence gate is exactly
    SearchResponse(hits=[], not_found=True, note=NOT_FOUND_ANSWER, strip=[], floor=<role floor, passed=False>)
    and does not depend on the query text, so a nonsense query and a restricted-only query are
    byte-equal for the same role. The query is never echoed. No totals, no 'hidden' counts."""

    mode: SearchMode
    hits: tuple[SearchHit, ...] = ()
    strip: tuple[StripPoint, ...] = ()
    floor: FloorInfo
    not_found: bool = False
    note: str = ""
    include_superseded: bool = False
