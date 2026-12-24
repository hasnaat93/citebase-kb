"""The five read-only tools over retrieval (plan 3.7). Owner: agent-core worker.

ToolRuntime binds a Principal at construction. `role` is never an argument. Inputs are validated
with models.tools.TOOL_INPUTS (extra forbidden, strict). Output text is capped at
config.TOOL_OUTPUT_CHARS and passage text is wrapped as
<passage id="p_.." doc="KB-.." untrusted="true" [suspected_instruction="true"]>...</passage>.
Search snippets are wrapped the same way: a snippet is document text too.
The runtime records every passage it returned (evidence) for the checker.

Decisions kept here so design.md can quote them:

* Ids. A string id that fails only the id pattern ('p_' plus 8 hex, 'KB-' plus 3 digits) is
  treated exactly like an unknown or forbidden id: the whole ToolResult is equal (text,
  is_error, error_code, passage ids) and the id is never echoed. A non-string id is a plain
  invalid input.
* Invalid input is returned as is_error with the field name and error type only, never the value.
* Output text is JSON with sorted keys and no None values. A `flags` object lists only the flags
  that are set. A not_found result is always the constant {"error":"not_found"}.
* The cap is applied before serialising: search drops trailing hits, read_passage cuts the
  text. Evidence is recorded only for what was returned in full: a cut passage is not evidence.
* Evidence: passages in search hits, passages read in full, and the passage a verify_quote call
  matched. Neighbour ids from read_passage are NOT evidence until the model reads them.
* find_conflicts and get_document_info report only documents in this role's index. The
  relations are already computed inside the visible set (retrieval.indexing), and every id is
  filtered against the index a second time here.
* verify_quote searches the principal's own passages only. A miss returns {"found":false} and
  nothing else, so it cannot be used to probe for text elsewhere.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from citebase.agent.trace import canonical_json, digest12
from citebase.answer.checker import Evidence
from citebase.answer.normalize import find_quote, reduce_text
from citebase.answer.schema import quote_problem
from citebase.config import NOT_FOUND_ANSWER, TOOL_OUTPUT_CHARS
from citebase.index_store import RoleIndex, load_role_index
from citebase.models.agent import ToolDescriptor
from citebase.models.docs import Chunk
from citebase.models.index import DiffValue
from citebase.models.search import Principal
from citebase.models.tools import (
    TOOL_INPUTS,
    TOOL_NAMES,
    DocInfoControl,
    FindConflictsInput,
    FindConflictsOutput,
    GetDocumentInfoInput,
    GetDocumentInfoOutput,
    ReadPassageInput,
    ReadPassageOutput,
    RelationView,
    SearchKbInput,
    SearchKbOutput,
    ToolHit,
    VerifyQuoteInput,
    VerifyQuoteOutput,
)
from citebase.retrieval.acl import AccessError, is_visible
from citebase.retrieval.search import flags_for, search

__all__ = [
    "ToolResult",
    "ToolRuntime",
    "wrap_passage",
    "tool_descriptions",
    "NOT_FOUND_TEXT",
    "digest_of",
]

NOT_FOUND_TEXT = '{"error":"not_found"}'
ID_FIELDS = frozenset({"passage_id", "doc_id"})
TRUNCATION_MARK = " [cut]"

_BREAKOUT = re.compile(r"<(?=/?\s*passage)", re.IGNORECASE)

tool_descriptions: dict[str, str] = {
    "search_kb": (
        "Search the knowledge base. Returns up to top_k passages, best first, each with a "
        "passage_id, document id, title, version, page, section, a short snippet, a score and "
        "flags (superseded_by, conflicts_with, outdated, untrusted_text, owner_missing). "
        "Superseded documents are left out unless include_superseded is true. When nothing "
        "matches, the result says so. Limit: 6 searches per run."
    ),
    "read_passage": (
        "Read one passage in full by passage_id, with its document metadata. With neighbors=1 "
        "the ids of the previous and next passage of the same document are listed; read them "
        "with another call. Limit: 10 per run."
    ),
    "get_document_info": (
        "Control block of one document (version, status, owner, dates, supersession chain) and "
        "its outline of section titles. Does not return the body. Limit: 4 per run."
    ),
    "find_conflicts": (
        "For one passage_id, list the other documents whose passages may disagree with it "
        "(with the differing values), and whether its document is superseded or supersedes "
        "another. The list is a heuristic for human review, not a verdict. Limit: 3 per run."
    ),
    "verify_quote": (
        "Check that a quote (5 to 60 words, at most 400 characters) appears in a passage. "
        "Optionally restrict the check to one passage_id. Returns found and where. "
        "Limit: 6 per run."
    ),
}


@dataclass
class ToolResult:
    output: BaseModel | None  # typed output model; None if the input was invalid
    text: str  # JSON text sent back to the model (canonical, capped)
    is_error: bool = False
    error_code: str = ""  # invalid_input | not_found | unknown_tool | ""
    passage_ids: list[str] = field(default_factory=list)  # passages the result contained


def digest_of(result: ToolResult) -> str:
    """The digest stored in traces and compared by replay: sha1[:12] of the result text."""
    return digest12(result.text)


def wrap_passage(chunk: Chunk, text: str | None = None) -> str:
    """The data wrapper. `text` defaults to the whole passage. A '<' that would open or close a
    passage tag is replaced by '<\\' so document text cannot break out of the wrapper; the
    replacement adds no letters or digits, so the checker's reduced stream is unchanged."""
    body = _BREAKOUT.sub("<\\\\", chunk.text if text is None else text)
    suspected = ' suspected_instruction="true"' if chunk.untrusted_flag else ""
    return (
        f'<passage id="{chunk.passage_id}" doc="{chunk.doc_id}" untrusted="true"{suspected}>'
        f"{body}</passage>"
    )


def _compact(value: Any, key: str = "") -> Any:
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if v is None or (key == "flags" and not v):
                continue
            out[k] = _compact(v, k)
        return out
    if isinstance(value, list):
        return [_compact(v, key) for v in value]
    return value


def _text_of(output: BaseModel) -> str:
    return canonical_json(_compact(output.model_dump(mode="json")), ensure_ascii=False)


def _strip_titles(schema: Any) -> Any:
    if isinstance(schema, dict):
        return {
            k: _strip_titles(v) for k, v in schema.items() if k != "title" or not isinstance(v, str)
        }
    if isinstance(schema, list):
        return [_strip_titles(v) for v in schema]
    return schema


def _invalid(detail: str) -> ToolResult:
    text = canonical_json({"error": "invalid_input", "detail": detail}, ensure_ascii=False)
    return ToolResult(output=None, text=text, is_error=True, error_code="invalid_input")


def _not_found(output: BaseModel) -> ToolResult:
    return ToolResult(output=output, text=NOT_FOUND_TEXT, error_code="not_found")


def _validation_detail(exc: ValidationError, known_fields: set[str]) -> str:
    """Field names and error types only. Never the offending value, and never a field name the
    model invented (an unknown key is reported as 'unknown_field')."""
    parts = []
    for error in exc.errors():
        head = error["loc"][0] if error["loc"] else None
        where = head if isinstance(head, str) and head in known_fields else "unknown_field"
        if not error["loc"]:
            where = "input"
        parts.append(f"{where}: {error['type']}")
    return "; ".join(dict.fromkeys(parts)) or "input"


def _only_bad_ids(exc: ValidationError) -> bool:
    errors = exc.errors()
    return bool(errors) and all(
        e["type"] == "string_pattern_mismatch" and len(e["loc"]) >= 1 and e["loc"][0] in ID_FIELDS
        for e in errors
    )


@dataclass
class ToolRuntime:
    principal: Principal
    index: RoleIndex | None = None
    index_dir: Path | None = None
    evidence: dict[str, Evidence] = field(default_factory=dict)
    _ix: RoleIndex = field(init=False, repr=False)
    _superseded: frozenset[str] = field(init=False, repr=False)
    _reduced: dict[str, str] | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        index = self.index
        if index is None:
            index = load_role_index(self.principal.role, self.index_dir)
        if index.role != self.principal.role:
            raise AccessError("index does not belong to the principal's role")
        self._ix = index
        self._superseded = frozenset(link.old_doc for link in index.relations.superseded)

    # ------------------------------------------------------------------ descriptors
    def descriptors(self) -> list[ToolDescriptor]:
        """Name, description and JSON Schema (from the input models) of all five tools."""
        return [
            ToolDescriptor(
                name=name,
                description=tool_descriptions[name],
                input_schema=_strip_titles(TOOL_INPUTS[name].model_json_schema()),
            )
            for name in TOOL_NAMES
        ]

    # ------------------------------------------------------------------ dispatch
    def call(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """Validate, run, record evidence. Never raises for bad model input: returns is_error."""
        model = TOOL_INPUTS.get(name)
        if model is None:
            text = canonical_json({"error": "unknown_tool"})
            return ToolResult(output=None, text=text, is_error=True, error_code="unknown_tool")
        if not isinstance(arguments, dict):
            return _invalid("input: dict_type")
        try:
            parsed = model.model_validate(arguments)
        except ValidationError as exc:
            if _only_bad_ids(exc):
                quote = arguments.get("quote")
                if name == "verify_quote" and isinstance(quote, str):
                    # same order as for a well-formed id: the quote is judged first
                    problem = quote_problem(quote)
                    if problem:
                        return _invalid(problem)
                return _not_found(_EMPTY_OUTPUTS[name]())
            return _invalid(_validation_detail(exc, set(model.model_fields)))
        handlers: dict[str, Callable[[Any], ToolResult]] = {
            "search_kb": self._search_kb,
            "read_passage": self._read_passage,
            "get_document_info": self._get_document_info,
            "find_conflicts": self._find_conflicts,
            "verify_quote": self._verify_quote,
        }
        return handlers[name](parsed)

    # ------------------------------------------------------------------ helpers
    def _chunk(self, passage_id: str) -> Chunk | None:
        chunk = self._ix.chunk_by_id.get(passage_id)
        if chunk is None or not is_visible(self.principal, chunk.acl):
            return None
        return chunk

    def _record(self, chunk: Chunk) -> None:
        self.evidence[chunk.passage_id] = Evidence(
            chunk=chunk,
            doc_title=self._ix.docs[chunk.doc_id].control.title,
            superseded=chunk.doc_id in self._superseded,
        )

    def _effective_status(self, doc_id: str) -> Any:
        status = self._ix.docs[doc_id].control.status
        return "superseded" if doc_id in self._superseded and status == "current" else status

    def _result(self, output: BaseModel, passages: list[Chunk]) -> ToolResult:
        for chunk in passages:
            self._record(chunk)
        return ToolResult(
            output=output, text=_text_of(output), passage_ids=[c.passage_id for c in passages]
        )

    # ------------------------------------------------------------------ search_kb
    def _search_kb(self, args: SearchKbInput) -> ToolResult:
        response = search(
            self.principal,
            args.query,
            index=self._ix,
            k=args.top_k,
            include_superseded=args.include_superseded,
        )
        if response.not_found or not response.hits:
            return ToolResult(
                output=SearchKbOutput(hits=[], note=NOT_FOUND_ANSWER),
                text=canonical_json({"hits": [], "note": NOT_FOUND_ANSWER}),
            )
        hits: list[ToolHit] = []
        chunks: list[Chunk] = []
        for hit in response.hits:
            chunk = self._ix.chunk_by_id[hit.passage_id]
            hits.append(
                ToolHit(
                    passage_id=hit.passage_id,
                    doc_id=hit.doc_id,
                    title=hit.title,
                    version=hit.version,
                    page=hit.page,
                    section=hit.section,
                    snippet=wrap_passage(chunk, hit.snippet),
                    score=hit.score,
                    flags=hit.flags,
                )
            )
            chunks.append(chunk)
        output = SearchKbOutput(hits=hits)
        while len(_text_of(output)) > TOOL_OUTPUT_CHARS and len(hits) > 1:
            hits.pop()
            chunks.pop()
            output = SearchKbOutput(hits=hits)
        return self._result(output, chunks)

    # ------------------------------------------------------------------ read_passage
    def _read_passage(self, args: ReadPassageInput) -> ToolResult:
        chunk = self._chunk(args.passage_id)
        if chunk is None:
            return _not_found(ReadPassageOutput(error="not_found"))
        neighbors: list[str] = []
        if args.neighbors:
            same_doc = [c for c in self._ix.chunks if c.doc_id == chunk.doc_id]
            same_doc.sort(key=lambda c: c.ordinal)
            at = next(i for i, c in enumerate(same_doc) if c.passage_id == chunk.passage_id)
            neighbors = [
                c.passage_id for c in same_doc[max(at - 1, 0) : at + 2] if c is not same_doc[at]
            ]
        doc = self._ix.docs[chunk.doc_id].control

        def build(text: str) -> ReadPassageOutput:
            return ReadPassageOutput(
                passage_id=chunk.passage_id,
                doc_id=chunk.doc_id,
                title=doc.title,
                version=doc.version,
                status=self._effective_status(chunk.doc_id),
                page=chunk.page,
                section=" > ".join(chunk.section_path),
                text=wrap_passage(chunk, text),
                neighbor_ids=neighbors,
                flags=flags_for(self._ix, chunk),
            )

        output = build(chunk.text)
        if len(_text_of(output)) <= TOOL_OUTPUT_CHARS:
            return self._result(output, [chunk])
        # A passage that does not fit is cut, and a cut passage is not evidence.
        keep = len(chunk.text)
        while (
            keep > 0
            and len(_text_of(build(chunk.text[:keep] + TRUNCATION_MARK))) > TOOL_OUTPUT_CHARS
        ):
            keep -= max(1, keep // 10)
        output = build(chunk.text[:keep] + TRUNCATION_MARK)
        return ToolResult(output=output, text=_text_of(output), passage_ids=[chunk.passage_id])

    # ------------------------------------------------------------------ get_document_info
    def _get_document_info(self, args: GetDocumentInfoInput) -> ToolResult:
        record = self._ix.docs.get(args.doc_id)
        if record is None:
            return _not_found(GetDocumentInfoOutput(error="not_found"))
        control = record.control
        visible = self._ix.docs
        links = self._ix.relations.superseded
        supersedes = {d for d in control.supersedes if d in visible}
        supersedes |= {link.old_doc for link in links if link.new_doc == args.doc_id}
        superseded_by = {d for d in control.superseded_by if d in visible}
        superseded_by |= {link.new_doc for link in links if link.old_doc == args.doc_id}
        output = GetDocumentInfoOutput(
            control=DocInfoControl(
                doc_id=control.doc_id,
                title=control.title,
                family=control.family,
                version=control.version,
                status=self._effective_status(args.doc_id),
                effective_from=control.effective_from.isoformat()
                if control.effective_from
                else None,
                effective_to=control.effective_to.isoformat() if control.effective_to else None,
                owner=control.owner,
                review_due=control.review_due.isoformat() if control.review_due else None,
                supersedes=sorted(d for d in supersedes if d in visible),
                superseded_by=sorted(d for d in superseded_by if d in visible),
            ),
            outline=list(record.outline),
        )
        return ToolResult(output=output, text=_text_of(output))

    # ------------------------------------------------------------------ find_conflicts
    def _find_conflicts(self, args: FindConflictsInput) -> ToolResult:
        chunk = self._chunk(args.passage_id)
        if chunk is None:
            return _not_found(FindConflictsOutput(error="not_found"))
        visible = self._ix.docs
        relations: list[RelationView] = []
        for pair in self._ix.relations.conflicts:
            if chunk.passage_id == pair.a_passage:
                other_doc, other_passage, differing = pair.b_doc, pair.b_passage, pair.differing
            elif chunk.passage_id == pair.b_passage:
                other_doc, other_passage = pair.a_doc, pair.a_passage
                differing = tuple(DiffValue(a=d.b, b=d.a) for d in pair.differing)
            else:
                continue
            if other_doc in visible and other_passage in self._ix.chunk_by_id:
                relations.append(
                    RelationView(
                        kind="conflict",
                        other_doc=other_doc,
                        other_passage=other_passage,
                        differing=list(differing),
                    )
                )
        for link in self._ix.relations.superseded:
            if link.old_doc == chunk.doc_id and link.new_doc in visible:
                relations.append(RelationView(kind="superseded_by", other_doc=link.new_doc))
            elif link.new_doc == chunk.doc_id and link.old_doc in visible:
                relations.append(RelationView(kind="supersedes", other_doc=link.old_doc))
        relations.sort(key=lambda r: (r.kind, r.other_doc, r.other_passage or ""))
        output = FindConflictsOutput(passage_id=chunk.passage_id, relations=relations)
        return ToolResult(output=output, text=_text_of(output), passage_ids=[chunk.passage_id])

    # ------------------------------------------------------------------ verify_quote
    def _reduced_streams(self) -> dict[str, str]:
        if self._reduced is None:
            self._reduced = {
                c.passage_id: reduce_text(c.text).stream
                for c in self._ix.chunks
                if is_visible(self.principal, c.acl)
            }
        return self._reduced

    def _verify_quote(self, args: VerifyQuoteInput) -> ToolResult:
        problem = quote_problem(args.quote)
        if problem:
            return _invalid(problem)
        wanted = reduce_text(args.quote).stream
        match: Chunk | None = None
        if args.passage_id is not None:
            candidate = self._chunk(args.passage_id)
            if candidate is None:
                return _not_found(VerifyQuoteOutput(found=False, error="not_found"))
            if wanted and wanted in self._reduced_streams()[candidate.passage_id]:
                match = candidate
        else:
            streams = self._reduced_streams()
            ordered = sorted(
                (c for c in self._ix.chunks if c.passage_id in streams),
                key=lambda c: (c.doc_id in self._superseded, c.doc_id, c.ordinal),
            )
            match = next((c for c in ordered if wanted and wanted in streams[c.passage_id]), None)
        if match is None or not find_quote(args.quote, match.text, match.passage_id).found:
            output = VerifyQuoteOutput(found=False)
            return ToolResult(output=output, text=_text_of(output))
        output = VerifyQuoteOutput(
            found=True,
            passage_id=match.passage_id,
            doc_id=match.doc_id,
            page=match.page,
            section=" > ".join(match.section_path),
        )
        return self._result(output, [match])


_EMPTY_OUTPUTS: dict[str, Callable[[], BaseModel]] = {
    "search_kb": lambda: SearchKbOutput(error="not_found"),
    "read_passage": lambda: ReadPassageOutput(error="not_found"),
    "get_document_info": lambda: GetDocumentInfoOutput(error="not_found"),
    "find_conflicts": lambda: FindConflictsOutput(error="not_found"),
    "verify_quote": lambda: VerifyQuoteOutput(found=False, error="not_found"),
}
