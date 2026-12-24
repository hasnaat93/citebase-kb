"""HTTP response shapes of the read-only API (plan 3.10). The UI is written against these.

Owner of additive changes: web-api worker. Search responses reuse models.search.SearchResponse
(plus `role`); the API never returns a total, a hidden count or anything about other roles.
Errors: {"error": "not_found"} (404) for unknown or forbidden ids, {"error": "bad_request"} (400/422)
for limits, nothing else. Query parameter `role` is one of config.ROLES.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from citebase.config import Role, SearchMode
from citebase.models.agent import ReplayResult
from citebase.models.docs import DocStatus, OutlineEntry
from citebase.models.index import Flags
from citebase.models.search import SearchResponse
from citebase.models.tools import VerifyQuoteOutput


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ApiError(_M):
    error: Literal["not_found", "bad_request"]


class RoleInfo(_M):
    role: Role
    groups: list[str]
    label: str


class RolesResponse(_M):
    roles: list[RoleInfo]
    security_statement: str
    invented_label: str


class ApiSearchResponse(_M):
    role: Role
    result: SearchResponse
    default_mode: SearchMode


class PassageResponse(_M):
    passage_id: str
    doc_id: str
    title: str
    version: str
    status: DocStatus
    page: int | None = None
    section: str = ""
    text: str  # raw passage text (the UI escapes it); not the wrapped tool form
    neighbor_ids: list[str] = []
    flags: Flags = Flags()


class DocPassageRef(_M):
    passage_id: str
    page: int | None = None
    section: str = ""
    flags: Flags = Flags()
    snippet: str


class DocResponse(_M):
    doc_id: str
    title: str
    family: str
    version: str
    status: DocStatus
    effective_from: str | None = None
    effective_to: str | None = None
    owner: str = ""
    review_due: str | None = None
    supersedes: list[str] = []  # visible documents only
    superseded_by: list[str] = []
    outline: list[OutlineEntry] = []
    passages: list[DocPassageRef] = []


class VerifyRequest(_M):
    role: Role
    quote: str
    passage_id: str | None = None


class VerifyDetail(_M):
    """Result of the Check-a-quote screen. `nearest` is only ever a visible passage."""

    verdict: Literal["found_exact", "found_normalised", "not_found"]
    match: VerifyQuoteOutput
    passage_text: str | None = None
    span_start: int | None = None
    span_end: int | None = None
    nearest_passage_id: str | None = None
    nearest_reason: Literal["altered_word", "number_mismatch", "different_passage"] | None = None
    longest_shared_run: str | None = None


class RunSummary(_M):
    run_id: str
    title: str
    recorded_role: Role
    viewable: bool
    outcome_tag: str  # answered | abstained | injection ignored | answer rejected
    date: str
    model: str
    driver: str
    steps: int
    tokens: int


class RunsResponse(_M):
    viewer_role: Role
    runs: list[RunSummary]
    banner: str  # "These are recordings of model decisions. The agent is not interactive ..."


class RunDetailResponse(_M):
    summary: RunSummary
    label: str  # "Recorded model decisions, live tools"
    replay: ReplayResult


class EvalFile(_M):
    name: str
    kind: str
    date: str
    command: str
    payload: dict[str, object]


class EvalsResponse(_M):
    files: list[EvalFile]


class HealthResponse(_M):
    ok: bool
    python: str
    roles_loaded: list[str]
    chunk_counts: dict[str, int]
