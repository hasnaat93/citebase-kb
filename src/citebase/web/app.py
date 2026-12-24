"""Read-only HTTP API (plan 3.10, 3.11, section 7). Owner: web-api worker.

Runtime imports allowed: fastapi, numpy, pydantic, the standard library and citebase modules that
do not import mcp, anthropic, pypdf, docx or reportlab (AC15). Nothing here calls a model.

Routes (all under /api; role is a query parameter and is checked against config.ROLES):
  GET  /api/roles                       the four demo roles and the two disclosure strings
  GET  /api/search?q&role&mode&include_superseded&k   retrieval.search with explain=True
  GET  /api/passage/{id}?role           one passage of that role's index
  GET  /api/doc/{id}?role               control block, visible-only supersession, outline, passages
  POST /api/verify {role, quote, passage_id?}   the quote checker over that role's passages only
  GET  /api/evals                       evals/results/*.json through models.evals.EvalEnvelope
  GET  /api/health                      operator endpoint: {ok, python, roles_loaded, chunk_counts}
  GET  /api/runs...                     web.runs (another order owns it)

Decisions kept here so docs/design.md can quote them:

* One response path. Every JSON body is built as bytes by `_json`, which refuses to exceed the
  cap (config.API_MAX_RESPONSE_BYTES, read from app.state at request time). Search responses are
  cut in a fixed order: BM25 term lists first, then whole explanations from the last hit back,
  then trailing hits. Doc and evals responses have their own cuts. A cut sets `truncated`.
* Error bodies are constants. Unknown routes, unknown ids and forbidden ids are the same code
  path and give the same bytes, headers included. No error echoes the input, and there is no
  FastAPI `detail` list.
* A role index is looked up with the role the caller named, nothing else. Passage, document and
  quote lookups use dictionaries and lists of that one index, so a restricted passage is not
  reachable even by a lookup bug: it is not in memory for that role.
* Quote check: reduced-stream containment (answer.normalize) decides found or not found. The
  nearest-passage search is a word-level longest common run, a sparse dynamic programme over
  per-passage word positions, so the cost is about the number of matching word pairs and not
  quote length times passage length. A quote needs the same minimum length as a checker quote
  (config.QUOTE_MIN_WORDS words and QUOTE_MIN_REDUCED_CHARS letters and digits).
* No rate limiter, no cookies, no CORS headers. Cache-Control is added to GET responses under
  /api by a small ASGI middleware, so the runs router gets it too.
* Static files: the hosted site gets public/ from the CDN, so nothing is mounted here. For local
  use start `uvicorn citebase.web.app:app` with CITEBASE_DEV_STATIC=1, which adds a catch-all GET
  route for public/. It is off unless that variable is set and is never set on the host.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal, cast

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from citebase import config
from citebase.answer.normalize import find_quote, reduce_text
from citebase.config import (
    API_CACHE_CONTROL,
    API_MAX_BODY_BYTES,
    API_MAX_K,
    API_MAX_QUERY_CHARS,
    DEFAULT_TOP_K,
    QUOTE_MIN_REDUCED_CHARS,
    QUOTE_MIN_WORDS,
    ROLE_GROUPS,
    ROLES,
    Role,
    SearchMode,
)
from citebase.index_store import RoleIndex, load_role_index
from citebase.models.docs import Chunk
from citebase.models.evals import EvalEnvelope
from citebase.models.search import Explanation, SearchHit, principal_for
from citebase.models.tools import VerifyQuoteOutput
from citebase.retrieval.search import flags_for, search, snippet_of
from citebase.web.models import (
    ApiError,
    ApiSearchResponse,
    DocPassageRef,
    DocResponse,
    EvalFile,
    EvalsResponse,
    HealthResponse,
    PassageResponse,
    RoleInfo,
    RolesResponse,
    VerifyDetail,
    VerifyRequest,
)
from citebase.web.runs import router as runs_router

log = logging.getLogger("citebase.web")

INDEX_DIR_ENV = "CITEBASE_INDEX_DIR"
DEV_STATIC_ENV = "CITEBASE_DEV_STATIC"

_JSON = "application/json"
_ErrorKind = Literal["not_found", "bad_request", "unavailable"]
_ROLE_LABELS: dict[Role, str] = {
    "support": "Support agent",
    "engineer": "Engineer",
    "ops_manager": "Operations manager",
    "compliance": "Compliance officer",
}
_EXPLANATION_TERMS_KEPT = 5  # BM25 terms kept per hit when a response must be shortened
_MAX_QUOTE_WORDS_SCANNED = 300
_MIN_NEAREST_RUN = 2  # words a passage must share with the quote to be called "nearest"


class IndexUnavailable(Exception):
    """A role index folder is missing or unreadable. The cause goes to the log, not the caller."""


# ------------------------------------------------------------------ response helpers
def _error(status: int, error: _ErrorKind, headers: dict[str, str] | None = None) -> Response:
    body = ApiError(error=error).model_dump_json().encode()
    return Response(body, status_code=status, media_type=_JSON, headers=headers)


def _not_found() -> Response:
    """The one answer for an unknown route, an unknown id and a forbidden id."""
    return _error(404, "not_found")


def _bad(status: int = 422) -> Response:
    return _error(status, "bad_request")


def _unavailable() -> Response:
    return _error(503, "unavailable")


def _cap(request: Request) -> int:
    return int(request.app.state.max_response_bytes)


def _size(model: BaseModel) -> int:
    return len(model.model_dump_json().encode())


def _json(request: Request, model: BaseModel, status: int = 200) -> Response:
    """Serialise and enforce the response cap. Callers shorten first; this is the last guard, so
    a body over the cap is never sent."""
    body = model.model_dump_json().encode()
    if len(body) > _cap(request):
        log.error("response of %s bytes exceeded the cap after truncation", len(body))
        return _unavailable()
    return Response(body, status_code=status, media_type=_JSON)


def _fewer_terms(explanation: Explanation | None) -> Explanation | None:
    if explanation is None:
        return None
    terms = sorted(explanation.bm25_terms, key=lambda t: (-t.contribution, t.term))
    return explanation.model_copy(update={"bm25_terms": tuple(terms[:_EXPLANATION_TERMS_KEPT])})


def fit_search_response(resp: ApiSearchResponse, cap: int) -> ApiSearchResponse | None:
    """Shorten a search response to at most `cap` bytes: BM25 term lists, then explanations from
    the last hit backwards, then trailing hits. None if even an empty hit list does not fit."""
    if _size(resp) <= cap:
        return resp

    def build(items: list[SearchHit]) -> ApiSearchResponse:
        result = resp.result.model_copy(update={"hits": tuple(items)})
        return resp.model_copy(update={"result": result, "truncated": True})

    hits = [
        h.model_copy(update={"explanation": _fewer_terms(h.explanation)}) if h.explanation else h
        for h in resp.result.hits
    ]
    out = build(hits)
    if _size(out) <= cap:
        return out
    for i in range(len(hits) - 1, -1, -1):
        hits[i] = hits[i].model_copy(update={"explanation": None})
        out = build(hits)
        if _size(out) <= cap:
            return out
    while hits:
        hits.pop()
        out = build(hits)
        if _size(out) <= cap:
            return out
    return None


class _HeadersMiddleware:
    """Cache-Control on GET responses under /api (never on POST), nosniff on everything.
    5xx responses and /api/health are never cacheable. No cookie or CORS header is ever set."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))
        cacheable_method = scope.get("method") in ("GET", "HEAD") and path.startswith("/api/")

        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                if cacheable_method and "cache-control" not in headers:
                    if message["status"] >= 500 or path == "/api/health":
                        headers["Cache-Control"] = "no-store"
                    else:
                        headers["Cache-Control"] = API_CACHE_CONTROL
            await send(message)

        await self.app(scope, receive, wrapped)


# ------------------------------------------------------------------ index access
def _index(request: Request, role: Role) -> RoleIndex:
    try:
        return load_role_index(role, request.app.state.index_dir)
    except Exception as exc:  # missing folder, bad json, bad npz: all the same to the caller
        log.error("role index %s could not be loaded: %s", role, type(exc).__name__)
        raise IndexUnavailable from None


def _doc_ids_in(idx: RoleIndex, ids: set[str], own: str) -> list[str]:
    return sorted(d for d in ids if d in idx.docs and d != own)


# ------------------------------------------------------------------ quote checking
_ASCII_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_WORD = re.compile(r"[^\W_]+")


def reduced_stream(text: str) -> str:
    """answer.normalize.reduce_text(text).stream, with a fast path for ASCII text (lower-casing
    and dropping everything but a-z and 0-9 is exactly what the full function does there)."""
    if text.isascii():
        return _ASCII_NON_ALNUM.sub("", text.lower())
    return reduce_text(text).stream


@dataclass(frozen=True)
class _Word:
    norm: str
    start: int  # offsets into the original text
    end: int


def _words(text: str) -> list[_Word]:
    return [
        _Word(unicodedata.normalize("NFKC", m.group()).casefold(), m.start(), m.end())
        for m in _WORD.finditer(text)
    ]


def _has_digit(token: str) -> bool:
    return any(ch.isdigit() for ch in token)


@dataclass
class _PassageWords:
    stream: str
    words: list[_Word]
    positions: dict[str, list[int]]
    numbers: frozenset[str]


@dataclass
class VerifyCorpus:
    """Per-role-index data for the quote checker, built once per loaded index."""

    index: RoleIndex
    passages: dict[str, _PassageWords] = field(default_factory=dict)

    @classmethod
    def build(cls, index: RoleIndex) -> VerifyCorpus:
        out: dict[str, _PassageWords] = {}
        for chunk in index.chunks:
            words = _words(chunk.text)
            positions: dict[str, list[int]] = {}
            for i, w in enumerate(words):
                positions.setdefault(w.norm, []).append(i)
            out[chunk.passage_id] = _PassageWords(
                stream=reduced_stream(chunk.text),
                words=words,
                positions=positions,
                numbers=frozenset(w.norm for w in words if _has_digit(w.norm)),
            )
        return cls(index, out)


def _corpus(request: Request, idx: RoleIndex) -> VerifyCorpus:
    cache: dict[str, VerifyCorpus] = request.app.state.verify_cache
    entry = cache.get(idx.role)
    if entry is None or entry.index is not idx:
        entry = VerifyCorpus.build(idx)
        cache[idx.role] = entry
    return entry


def longest_common_run(
    quote_words: list[str], positions: dict[str, list[int]]
) -> tuple[int, int, int]:
    """Longest run of consecutive words shared by the quote and one passage: (length, index of
    the run's last word in the quote, index of its last word in the passage). Sparse dynamic
    programme: only word pairs that are equal are visited. Length 0 means nothing is shared."""
    best = (0, -1, -1)
    previous: dict[int, int] = {}
    for qi, word in enumerate(quote_words):
        current: dict[int, int] = {}
        for pj in positions.get(word, ()):
            length = previous.get(pj - 1, 0) + 1
            current[pj] = length
            if length > best[0]:
                best = (length, qi, pj)
        previous = current
    return best


def _too_short(quote: str) -> bool:
    return (
        len(quote.split()) < QUOTE_MIN_WORDS or len(reduced_stream(quote)) < QUOTE_MIN_REDUCED_CHARS
    )


def verify_quote(corpus: VerifyCorpus, quote: str, passage_id: str | None) -> VerifyDetail | None:
    """The Check-a-quote result over one role's passages. None means that `passage_id` is not in
    this role's index (the route answers it exactly like an unknown id)."""
    idx = corpus.index
    given: Chunk | None = None
    if passage_id is not None:
        given = idx.chunk_by_id.get(passage_id)
        if given is None:
            return None
    wanted = reduced_stream(quote)

    holder: Chunk | None = None
    if wanted:
        if given is not None and wanted in corpus.passages[given.passage_id].stream:
            holder = given
        else:
            holder = next(
                (c for c in idx.chunks if wanted in corpus.passages[c.passage_id].stream), None
            )

    if holder is not None and (given is None or holder is given):
        match = find_quote(quote, holder.text, holder.passage_id)
        if match.found and match.span is not None:
            return VerifyDetail(
                verdict="found_exact" if match.exact else "found_normalised",
                match=VerifyQuoteOutput(
                    found=True,
                    passage_id=holder.passage_id,
                    doc_id=holder.doc_id,
                    page=holder.page,
                    section=" > ".join(holder.section_path),
                ),
                passage_text=holder.text,
                span_start=match.span.start,
                span_end=match.span.end,
            )
        holder = None  # the fast stream and the exact finder disagreed: report not found

    quote_words = _words(quote)[:_MAX_QUOTE_WORDS_SCANNED]
    norms = [w.norm for w in quote_words]
    nearest: Chunk | None = None
    best = (0, -1, -1)
    if holder is not None:  # the text is in a different visible passage than the one cited
        nearest = holder
        best = longest_common_run(norms, corpus.passages[holder.passage_id].positions)
    else:
        for chunk in idx.chunks:
            run = longest_common_run(norms, corpus.passages[chunk.passage_id].positions)
            if run[0] > best[0]:
                best, nearest = run, chunk
        if best[0] < _MIN_NEAREST_RUN:
            nearest = None
    detail = VerifyDetail(verdict="not_found", match=VerifyQuoteOutput(found=False))
    if nearest is None:
        return detail

    passage = corpus.passages[nearest.passage_id]
    length, q_end, p_end = best
    reason: Literal["altered_word", "number_mismatch", "different_passage"]
    if holder is not None:
        reason = "different_passage"
    elif {n for n in norms if _has_digit(n)} - passage.numbers:
        reason = "number_mismatch"
    else:
        reason = "altered_word"
    update: dict[str, object] = {
        "nearest_passage_id": nearest.passage_id,
        "nearest_reason": reason,
        "passage_text": nearest.text,
    }
    if length:
        q_first, p_first = q_end - length + 1, p_end - length + 1
        update["longest_shared_run"] = quote[quote_words[q_first].start : quote_words[q_end].end]
        update["span_start"] = passage.words[p_first].start
        update["span_end"] = passage.words[p_end].end
    return detail.model_copy(update=update)


# ------------------------------------------------------------------ routes
router = APIRouter()


@router.get("/roles")
def roles_route(request: Request) -> Response:
    body = RolesResponse(
        roles=[
            RoleInfo(role=r, groups=sorted(ROLE_GROUPS[r]), label=_ROLE_LABELS[r]) for r in ROLES
        ],
        security_statement=config.SECURITY_STATEMENT,
        invented_label=config.INVENTED_LABEL,
    )
    return _json(request, body)


@router.get("/search")
def search_route(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=API_MAX_QUERY_CHARS)],
    role: Annotated[Role, Query()],
    mode: Annotated[SearchMode | None, Query()] = None,
    include_superseded: Annotated[bool, Query()] = False,
    k: Annotated[int, Query(ge=1, le=API_MAX_K)] = DEFAULT_TOP_K,
) -> Response:
    if not q.strip():
        return _bad()
    idx = _index(request, role)
    result = search(
        principal_for(role),
        q,
        index=idx,
        mode=mode,
        include_superseded=include_superseded,
        k=k,
        explain=True,
    )
    body = ApiSearchResponse(role=role, result=result, default_mode=idx.meta.default_mode)
    fitted = fit_search_response(body, _cap(request))
    if fitted is None:
        return _unavailable()
    return _json(request, fitted)


@router.get("/passage/{passage_id}")
def passage_route(request: Request, passage_id: str, role: Annotated[Role, Query()]) -> Response:
    idx = _index(request, role)
    chunk = idx.chunk_by_id.get(passage_id)
    if chunk is None:
        return _not_found()
    control = idx.docs[chunk.doc_id].control
    siblings = [c for c in idx.chunks if c.doc_id == chunk.doc_id]  # in ordinal order
    at = next(i for i, c in enumerate(siblings) if c.passage_id == passage_id)
    neighbors = [siblings[i].passage_id for i in (at - 1, at + 1) if 0 <= i < len(siblings)]
    body = PassageResponse(
        passage_id=chunk.passage_id,
        doc_id=chunk.doc_id,
        title=control.title,
        version=control.version,
        status=control.status,
        page=chunk.page,
        section=" > ".join(chunk.section_path),
        text=chunk.text,
        neighbor_ids=neighbors,
        flags=flags_for(idx, chunk),
    )
    return _json(request, body)


@router.get("/doc/{doc_id}")
def doc_route(request: Request, doc_id: str, role: Annotated[Role, Query()]) -> Response:
    idx = _index(request, role)
    record = idx.docs.get(doc_id)
    if record is None:
        return _not_found()
    c = record.control
    links = idx.relations.superseded
    supersedes = set(c.supersedes) | {x.old_doc for x in links if x.new_doc == doc_id}
    superseded_by = set(c.superseded_by) | {x.new_doc for x in links if x.old_doc == doc_id}
    refs = [
        DocPassageRef(
            passage_id=ch.passage_id,
            page=ch.page,
            section=" > ".join(ch.section_path),
            flags=flags_for(idx, ch),
            snippet=snippet_of(ch.text),
        )
        for ch in idx.chunks
        if ch.doc_id == doc_id
    ]
    body = DocResponse(
        doc_id=c.doc_id,
        title=c.title,
        family=c.family,
        version=c.version,
        status=c.status,
        effective_from=c.effective_from.isoformat() if c.effective_from else None,
        effective_to=c.effective_to.isoformat() if c.effective_to else None,
        owner=c.owner,
        review_due=c.review_due.isoformat() if c.review_due else None,
        supersedes=_doc_ids_in(idx, supersedes, doc_id),
        superseded_by=_doc_ids_in(idx, superseded_by, doc_id),
        outline=list(record.outline),
        passages=refs,
    )
    cap = _cap(request)
    while _size(body) > cap and body.passages:
        body = body.model_copy(update={"passages": body.passages[:-1], "truncated": True})
    return _json(request, body)


async def _read_body(request: Request) -> bytes | None:
    """The request body, or None if it is over the cap. Counts bytes as they arrive, so a
    chunked body without Content-Length is stopped too."""
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > API_MAX_BODY_BYTES:
        return None
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > API_MAX_BODY_BYTES:
            return None
    return bytes(buf)


@router.post("/verify")
async def verify_route(request: Request) -> Response:
    raw = await _read_body(request)
    if raw is None:
        return _bad(413)
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return _bad(400)
    try:
        req = VerifyRequest.model_validate(data)
    except ValidationError:
        return _bad(422)
    if _too_short(req.quote):
        return _bad(422)
    idx = _index(request, req.role)
    corpus = _corpus(request, idx)
    detail = await run_in_threadpool(verify_quote, corpus, req.quote, req.passage_id)
    if detail is None:
        return _not_found()
    return _json(request, detail)


def _read_evals(results_dir: Path) -> list[EvalFile]:
    if not results_dir.is_dir():
        return []
    out: list[EvalFile] = []
    for path in sorted(results_dir.glob("*.json")):
        try:
            env = EvalEnvelope.model_validate_json(path.read_bytes())
        except (OSError, ValueError):
            log.warning("eval result %s is not a valid envelope and was skipped", path.name)
            continue
        out.append(
            EvalFile(
                name=path.name,
                kind=env.kind,
                date=env.date,
                command=env.command,
                payload=env.payload,
                commit=env.commit,
                model=env.model,
                driver=env.driver,
                n=env.n,
            )
        )
    return out


@router.get("/evals")
def evals_route(request: Request) -> Response:
    files = _read_evals(Path(request.app.state.results_dir))
    body = EvalsResponse(files=files)
    cap = _cap(request)
    if _size(body) > cap:
        # Leave out the largest payloads first, then trailing files, until it fits.
        for i in sorted(range(len(files)), key=lambda i: -len(json.dumps(files[i].payload))):
            files[i] = files[i].model_copy(update={"payload": {}, "payload_omitted": True})
            body = EvalsResponse(files=files, truncated=True)
            if _size(body) <= cap:
                break
        while _size(body) > cap and files:
            files.pop()
            body = EvalsResponse(files=files, truncated=True)
    return _json(request, body)


@router.get("/health")
def health_route(request: Request) -> Response:
    loaded: list[str] = []
    counts: dict[str, int] = {}
    for role in ROLES:
        try:
            idx = load_role_index(role, request.app.state.index_dir)
        except Exception as exc:  # reported as "not loaded", never as a message
            log.error("health: role index %s not loaded: %s", role, type(exc).__name__)
            continue
        loaded.append(role)
        counts[role] = len(idx.chunks)
    ok = len(loaded) == len(ROLES) and all(n > 0 for n in counts.values())
    body = HealthResponse(
        ok=ok, python=platform.python_version(), roles_loaded=loaded, chunk_counts=counts
    )
    return _json(request, body, status=200 if ok else 503)


# ------------------------------------------------------------------ app factory
async def _on_validation_error(request: Request, exc: Exception) -> Response:
    return _bad(422)


async def _on_http_exception(request: Request, exc: Exception) -> Response:
    err = cast(StarletteHTTPException, exc)
    if err.status_code == 404:
        return _not_found()
    return _error(err.status_code, "bad_request", headers=dict(err.headers or {}))


async def _on_unavailable(request: Request, exc: Exception) -> Response:
    return _unavailable()


def _add_dev_static(app: FastAPI, root: Path) -> None:
    """Local use only (see the module docstring). Serves files under `root`, nothing else."""
    base = root.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def static_route(path: str) -> Response:
        if path == "api" or path.startswith("api/"):
            return _not_found()
        target = (base / (path or "index.html")).resolve()
        if target.is_dir():
            target = target / "index.html"
        if not target.is_relative_to(base) or not target.is_file():
            return _not_found()
        return FileResponse(target)


def create_app(
    index_dir: Path | None = None,
    traces_dir: Path | None = None,
    *,
    results_dir: Path | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    """Build the app. Nothing is read from disk here: indexes load on first use.

    index_dir: argument, else CITEBASE_INDEX_DIR, else config.INDEX_DIR (resolved from this
    file, never from the working directory). traces_dir and results_dir default to the config
    paths. static_dir turns on the dev-only static route (also CITEBASE_DEV_STATIC=1)."""
    app = FastAPI(title="citebase-kb", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.index_dir = Path(index_dir or os.environ.get(INDEX_DIR_ENV) or config.INDEX_DIR)
    app.state.traces_dir = Path(traces_dir or config.TRACES_DIR)
    app.state.results_dir = Path(results_dir or config.RESULTS_DIR)
    app.state.max_response_bytes = config.API_MAX_RESPONSE_BYTES
    app.state.verify_cache = {}
    app.add_middleware(_HeadersMiddleware)
    app.add_exception_handler(RequestValidationError, _on_validation_error)
    app.add_exception_handler(StarletteHTTPException, _on_http_exception)
    app.add_exception_handler(IndexUnavailable, _on_unavailable)
    app.include_router(router, prefix="/api")
    app.include_router(runs_router, prefix="/api")
    if static_dir is None and os.environ.get(DEV_STATIC_ENV) == "1":
        static_dir = config.ROOT / "public"
    if static_dir is not None:
        _add_dev_static(app, static_dir)
    return app


app = create_app()
