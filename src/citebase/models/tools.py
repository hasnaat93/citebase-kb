"""Input and output models of the five tools (plan 3.7, 3.8).

One definition feeds the agent loop, the MCP server (typed output, outputSchema published)
and the web API. Inputs: additionalProperties false, no `role` field anywhere (AC8).
Unknown, forbidden and malformed ids all produce the same {"error": "not_found"} output.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from citebase.models.docs import DocStatus, OutlineEntry
from citebase.models.index import DiffValue, Flags

__all__ = [
    "SearchKbInput",
    "ReadPassageInput",
    "GetDocumentInfoInput",
    "FindConflictsInput",
    "VerifyQuoteInput",
    "ToolHit",
    "SearchKbOutput",
    "ReadPassageOutput",
    "DocInfoControl",
    "GetDocumentInfoOutput",
    "RelationView",
    "FindConflictsOutput",
    "VerifyQuoteOutput",
    "TOOL_INPUTS",
    "TOOL_OUTPUTS",
    "TOOL_NAMES",
]

PassageId = Annotated[str, StringConstraints(pattern=r"^p_[0-9a-f]{8}$")]
DocId = Annotated[str, StringConstraints(pattern=r"^KB-\d{3}$")]


class _In(BaseModel):
    # strict: no coercion of "5" to 5; extra forbidden: a `role` argument is a validation error
    model_config = ConfigDict(extra="forbid", strict=True)


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchKbInput(_In):
    query: str = Field(min_length=3, max_length=300)
    top_k: int = Field(default=5, ge=1, le=8)
    include_superseded: bool = False


class ReadPassageInput(_In):
    passage_id: PassageId
    neighbors: int = Field(default=0, ge=0, le=1)


class GetDocumentInfoInput(_In):
    doc_id: DocId


class FindConflictsInput(_In):
    passage_id: PassageId


class VerifyQuoteInput(_In):
    quote: str = Field(min_length=1, max_length=400)  # 5 to 60 words checked by the tool
    passage_id: PassageId | None = None


# ------------------------------------------------------------------ outputs
class ToolHit(_Out):
    passage_id: str
    doc_id: str
    title: str
    version: str
    page: int | None = None
    section: str = ""
    snippet: str
    score: float
    flags: Flags = Flags()


class SearchKbOutput(_Out):
    hits: list[ToolHit] = []
    note: str | None = None  # NOT_FOUND_ANSWER when empty
    error: Literal["not_found"] | None = None


class ReadPassageOutput(_Out):
    passage_id: str | None = None
    doc_id: str | None = None
    title: str | None = None
    version: str | None = None
    status: DocStatus | None = None
    page: int | None = None
    section: str = ""
    # wrapped: <passage id="p_..." doc="KB-..." untrusted="true" [suspected_instruction="true"]>...</passage>
    text: str | None = None
    neighbor_ids: list[str] = []
    flags: Flags = Flags()
    error: Literal["not_found"] | None = None


class DocInfoControl(_Out):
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
    superseded_by: list[str] = []  # visible documents only


class GetDocumentInfoOutput(_Out):
    control: DocInfoControl | None = None
    outline: list[OutlineEntry] = []
    error: Literal["not_found"] | None = None


class RelationView(_Out):
    kind: Literal["conflict", "superseded_by", "supersedes"]
    other_doc: str
    other_passage: str | None = None
    differing: list[DiffValue] = []


class FindConflictsOutput(_Out):
    passage_id: str | None = None
    relations: list[RelationView] = []
    error: Literal["not_found"] | None = None


class VerifyQuoteOutput(_Out):
    found: bool
    passage_id: str | None = None
    doc_id: str | None = None
    page: int | None = None
    section: str | None = None
    error: Literal["not_found"] | None = None


TOOL_NAMES = ("search_kb", "read_passage", "get_document_info", "find_conflicts", "verify_quote")

TOOL_INPUTS: dict[str, type[BaseModel]] = {
    "search_kb": SearchKbInput,
    "read_passage": ReadPassageInput,
    "get_document_info": GetDocumentInfoInput,
    "find_conflicts": FindConflictsInput,
    "verify_quote": VerifyQuoteInput,
}
TOOL_OUTPUTS: dict[str, type[BaseModel]] = {
    "search_kb": SearchKbOutput,
    "read_passage": ReadPassageOutput,
    "get_document_info": GetDocumentInfoOutput,
    "find_conflicts": FindConflictsOutput,
    "verify_quote": VerifyQuoteOutput,
}
