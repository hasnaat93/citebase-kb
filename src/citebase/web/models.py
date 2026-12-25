"""HTTP response shapes of the read-only API. The UI is written against these.

Search responses reuse models.search.SearchResponse (plus `role`); the API never returns a total, a hidden count or anything about other roles.
Errors (ApiError, never an echo of the input, never a `detail` list):
  404 {"error": "not_found"}      unknown route, unknown id, forbidden id (identical bytes)
  400/413/422 {"error": "bad_request"}  unreadable JSON (400), body over 4 KB (413), a limit or an
                                  unknown role (422)
  503 {"error": "unavailable"}    an index folder could not be loaded
Query parameter `role` is one of config.ROLES. Fields with a default are additive: `truncated` says that a response was cut to fit the size cap.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from citebase.config import API_MAX_QUOTE_CHARS, Role, SearchMode
from citebase.models.agent import ReplayResult
from citebase.models.docs import DocStatus, OutlineEntry
from citebase.models.index import DiffValue, Flags
from citebase.models.search import SearchResponse
from citebase.models.tools import VerifyQuoteOutput


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ApiError(_M):
    error: Literal["not_found", "bad_request", "unavailable"]


class RoleInfo(_M):
    role: Role
    groups: list[str]
    label: str


class RolesResponse(_M):
    roles: list[RoleInfo]
    security_statement: str
    invented_label: str


class ConflictingPassage(_M):
    """The passage a hit conflicts with, from the role's own relations (it is in the caller's
    role index, so it is visible to the caller). `differing` is oriented from the hit: `a` is the
    value in the hit's passage, `b` the one in this passage. `in_results` says the passage is
    also one of the hits."""

    hit_passage_id: str
    passage_id: str
    doc_id: str
    title: str
    version: str
    section: str = ""
    snippet: str
    differing: list[DiffValue] = []
    in_results: bool = False


class ApiSearchResponse(_M):
    role: Role
    result: SearchResponse
    default_mode: SearchMode
    conflicts: list[ConflictingPassage] = []  # at most MAX_CONFLICTS_SHOWN, in hit order
    truncated: bool = False  # explanation payloads (then hits) were cut to fit the response cap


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
    truncated: bool = False  # trailing passages were left out to fit the response cap


class VerifyRequest(_M):
    role: Role
    quote: str = Field(min_length=1, max_length=API_MAX_QUOTE_CHARS)
    passage_id: str | None = Field(default=None, max_length=64)


class VerifyDetail(_M):
    """Result of the Check-a-quote screen. Every passage named or shown here is in the caller's own
    role index. `passage_text` is the passage that matched (found) or the nearest passage (not
    found); `span_start` and `span_end` are offsets into it: the matched quote, or the longest
    shared run. A failure carries no sentence about whether the text exists elsewhere."""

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
    outcome_tag: str  # outcome name, plus '; flagged passage (not) cited' when one was returned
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
    commit: str = ""
    model: str | None = None
    driver: str | None = None
    n: int | None = None
    payload_omitted: bool = False  # payload left out to fit the response cap; read the file


class EvalsResponse(_M):
    files: list[EvalFile]
    truncated: bool = False


class HealthResponse(_M):
    ok: bool
    python: str
    roles_loaded: list[str]
    chunk_counts: dict[str, int]
