"""AC19: the hosted API is bounded (plan 3.10, section 7 resource exhaustion and CDN rows).

Oversize query, body, k and quote are refused with a 4xx; responses are capped (the cap is read
from app.state at request time, so these tests can lower it: the fixture index never gets near
64 KB); GET responses carry Cache-Control; nothing sets a cookie or a CORS header.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator, Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from citebase import config
from citebase.config import ROLES
from citebase.index_store import RoleIndex, clear_index_cache, write_role_index
from citebase.models.docs import Chunk
from citebase.models.search import Explanation, SearchHit, SearchResponse, TermContribution
from citebase.web.app import VerifyCorpus, create_app, fit_search_response, verify_quote
from citebase.web.models import ApiError, ApiSearchResponse, DocResponse, EvalsResponse
from tests.fixtures_index import fixture_role_index, passage_id_of

BAD_REQUEST = b'{"error":"bad_request"}'
QUERY = "door-open alarm minutes trailer"


@pytest.fixture(scope="module")
def index_dir(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    base = tmp_path_factory.mktemp("limits_index")
    for role in ROLES:
        write_role_index(fixture_role_index(role), base / role)
    yield base
    clear_index_cache()


@pytest.fixture
def client(index_dir: Path, tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(index_dir, tmp_path / "traces", results_dir=tmp_path / "results")
    with TestClient(app) as c:
        yield c


def _get_search(c: TestClient, **params: Any) -> tuple[int, bytes]:
    query: dict[str, Any] = {"role": "support", "q": QUERY, **params}
    r = c.get("/api/search", params=query)
    return r.status_code, r.content


# ------------------------------------------------------------------ query, k, role
def test_query_length_limit_is_exactly_300_characters(client: TestClient) -> None:
    ok = ("alarm " * 60)[:300]
    assert len(ok) == config.API_MAX_QUERY_CHARS
    assert _get_search(client, q=ok)[0] == 200
    status, body = _get_search(client, q=ok + "x")
    assert status == 422 and body == BAD_REQUEST
    assert _get_search(client, q="x" * 5000)[0] == 422


@pytest.mark.parametrize("q", ["", " ", "   \t  "])
def test_empty_and_blank_queries_are_refused(client: TestClient, q: str) -> None:
    status, body = _get_search(client, q=q)
    assert status == 422 and body == BAD_REQUEST


@pytest.mark.parametrize("k", [0, -1, 11, 100, "abc", "1.5", ""])
def test_k_outside_one_to_ten_is_refused(client: TestClient, k: object) -> None:
    status, body = _get_search(client, k=k)
    assert status == 422 and body == BAD_REQUEST


@pytest.mark.parametrize("k", [1, 5, 10])
def test_k_inside_the_limit_is_served(client: TestClient, k: int) -> None:
    status, body = _get_search(client, k=k)
    body_model = ApiSearchResponse.model_validate_json(body)
    assert status == 200 and len(body_model.result.hits) <= k


@pytest.mark.parametrize(
    "role",
    ["admin", "Support", "SUPPORT", "support ", "../engineer", "", "all", "support,engineer"],
)
def test_role_outside_the_allow_list_is_refused_everywhere(client: TestClient, role: str) -> None:
    pid = passage_id_of("KB-001", 0)
    for url in (
        f"/api/search?q={QUERY}&role={role}",
        f"/api/passage/{pid}?role={role}",
        "/api/doc/KB-001?role=" + role,
    ):
        r = client.get(url.replace(" ", "%20").replace(",", "%2C"))
        assert r.status_code == 422 and r.content == BAD_REQUEST, url
    r = client.post("/api/verify", json={"role": role, "quote": "x" * 50})
    assert r.status_code == 422 and r.content == BAD_REQUEST


def test_role_is_required(client: TestClient) -> None:
    pid = passage_id_of("KB-001", 0)
    for url in (f"/api/search?q={QUERY}", f"/api/passage/{pid}", "/api/doc/KB-001"):
        r = client.get(url)
        assert r.status_code == 422 and r.content == BAD_REQUEST, url
    assert client.post("/api/verify", json={"quote": "x" * 50}).status_code == 422


# ------------------------------------------------------------------ body and quote
def _padded(payload: Mapping[str, object], size: int) -> bytes:
    """A valid JSON document of exactly `size` bytes (trailing whitespace is legal JSON)."""
    raw = json.dumps(payload).encode()
    assert len(raw) <= size
    return raw + b" " * (size - len(raw))


QUOTE = "After the alarm, call the driver and ask them to close the door."


def test_body_limit_is_exactly_4096_bytes(client: TestClient) -> None:
    payload = {"role": "support", "quote": QUOTE}
    at_cap = client.post("/api/verify", content=_padded(payload, config.API_MAX_BODY_BYTES))
    assert at_cap.status_code == 200
    over = client.post("/api/verify", content=_padded(payload, config.API_MAX_BODY_BYTES + 1))
    assert over.status_code == 413 and over.content == BAD_REQUEST


def test_a_huge_body_is_refused_without_being_parsed(client: TestClient) -> None:
    r = client.post("/api/verify", content=b"[" * 2_000_000)
    assert r.status_code == 413 and r.content == BAD_REQUEST


def test_a_chunked_body_without_content_length_is_counted_as_it_arrives(
    client: TestClient,
) -> None:
    def chunks() -> Iterator[bytes]:
        yield b'{"role": "support", "quote": "'
        for _ in range(50):
            yield b"a" * 200
        yield b'"}'

    r = client.post("/api/verify", content=chunks())
    assert r.status_code == 413 and r.content == BAD_REQUEST


def test_quote_limit_is_exactly_1200_characters(client: TestClient) -> None:
    word = "alarm "
    ok = (word * 201)[: config.API_MAX_QUOTE_CHARS]
    assert len(ok) == 1200
    r = client.post("/api/verify", json={"role": "support", "quote": ok})
    assert r.status_code == 200 and r.json()["verdict"] == "not_found"
    r = client.post("/api/verify", json={"role": "support", "quote": ok + "x"})
    assert r.status_code == 422 and r.content == BAD_REQUEST
    r = client.post("/api/verify", json={"role": "support", "quote": "é" * 1201})
    assert r.status_code == 422


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (b"", 400),
        (b"{not json", 400),
        (b"\xff\xfe\x00", 400),
        (b"[" * 4000, 400),
        (b"[]", 422),
        (b'"text"', 422),
        (b"null", 422),
        (b'{"role": "support"}', 422),
        (b'{"role": "support", "quote": 5}', 422),
        (b'{"role": "support", "quote": ""}', 422),
        (b'{"role": "support", "quote": "a long enough quote for the floor", "x": 1}', 422),
        (
            b'{"role": "support", "quote": "a long enough quote for the floor", "passage_id": 5}',
            422,
        ),
        (
            b'{"role": "support", "quote": "a long enough quote for the floor", "passage_id": "'
            + b"p" * 65
            + b'"}',
            422,
        ),
    ],
)
def test_malformed_verify_bodies_get_a_4xx_and_the_error_shape(
    client: TestClient, body: bytes, status: int
) -> None:
    r = client.post("/api/verify", content=body)
    assert r.status_code == status and r.content == BAD_REQUEST


# ------------------------------------------------------------------ response cap
def _search_bytes(c: TestClient, **params: Any) -> tuple[int, bytes]:
    return _get_search(c, k=10, **params)


def test_search_response_is_never_over_the_cap_and_is_cut_explanations_first(
    client: TestClient,
) -> None:
    status, full = _search_bytes(client)
    full_model = ApiSearchResponse.model_validate_json(full)
    n_hits = len(full_model.result.hits)
    assert status == 200 and n_hits >= 3 and not full_model.truncated
    assert all(h.explanation is not None for h in full_model.result.hits)

    seen_truncated = False
    dropped_hits = False
    for cap in range(len(full) - 1, 200, -23):
        client.app.state.max_response_bytes = cap  # type: ignore[attr-defined]
        status, body = _search_bytes(client)
        assert len(body) <= cap, cap
        if status != 200:
            assert status == 503 and body == b'{"error":"unavailable"}'
            continue
        model = ApiSearchResponse.model_validate_json(body)
        seen_truncated = seen_truncated or model.truncated
        assert model.truncated
        hits = model.result.hits
        if len(hits) == n_hits:
            # Nothing was dropped yet: explanations went first, and only from the end backwards.
            has = [h.explanation is not None for h in hits]
            assert has == sorted(has, reverse=True), cap
        else:
            dropped_hits = True
            # Hits are dropped from the end, never reordered.
            assert [h.passage_id for h in hits] == [
                h.passage_id for h in full_model.result.hits[: len(hits)]
            ]
    assert seen_truncated and dropped_hits


def test_just_under_the_full_size_keeps_every_hit(client: TestClient) -> None:
    _, full = _search_bytes(client)
    client.app.state.max_response_bytes = len(full) - 1  # type: ignore[attr-defined]
    status, body = _search_bytes(client)
    model = ApiSearchResponse.model_validate_json(body)
    assert status == 200 and model.truncated
    assert len(model.result.hits) == len(ApiSearchResponse.model_validate_json(full).result.hits)


def _hit(i: int, terms: int) -> SearchHit:
    return SearchHit(
        passage_id=f"p_{i:08x}",
        doc_id="KB-001",
        title="t",
        version="1.0",
        snippet="s" * 300,
        score=1.0,
        evidence=2.0,
        explanation=Explanation(
            bm25_terms=tuple(
                TermContribution(term=f"term{j}", idf=1.5, tf=2, contribution=float(j))
                for j in range(terms)
            )
        ),
    )


def _response(n_hits: int, terms: int) -> ApiSearchResponse:
    result = SearchResponse(
        mode="hybrid",
        hits=tuple(_hit(i, terms) for i in range(n_hits)),
        floor={"threshold": 1.0, "passed": True},
    )
    return ApiSearchResponse(role="support", result=result, default_mode="hybrid")


def test_fit_search_response_at_the_real_cap_trims_term_lists_before_anything_else() -> None:
    big = _response(10, 800)
    assert len(big.model_dump_json()) > config.API_MAX_RESPONSE_BYTES
    fitted = fit_search_response(big, config.API_MAX_RESPONSE_BYTES)
    assert fitted is not None and fitted.truncated
    assert len(fitted.model_dump_json().encode()) <= config.API_MAX_RESPONSE_BYTES
    assert len(fitted.result.hits) == 10
    assert all(
        h.explanation is not None and len(h.explanation.bm25_terms) == 5 for h in fitted.result.hits
    )
    # the kept terms are the strongest ones
    assert [t.term for t in fitted.result.hits[0].explanation.bm25_terms][:1] == ["term799"]  # type: ignore[union-attr]


def test_fit_search_response_drops_explanations_then_hits_and_may_give_up() -> None:
    big = _response(10, 800)
    no_terms_budget = len(_response(10, 0).model_dump_json().encode()) + 100
    fitted = fit_search_response(big, no_terms_budget)
    assert fitted is not None and len(fitted.result.hits) == 10
    has = [h.explanation is not None for h in fitted.result.hits]
    assert has == sorted(has, reverse=True) and not has[-1]  # dropped from the last hit back
    tiny = fit_search_response(big, 1500)
    assert tiny is not None and 0 < len(tiny.result.hits) < 10
    assert len(tiny.model_dump_json().encode()) <= 1500
    assert fit_search_response(big, 10) is None
    small = _response(2, 3)
    assert fit_search_response(small, config.API_MAX_RESPONSE_BYTES) is small  # untouched


def test_the_cap_comes_from_config(client: TestClient) -> None:
    assert client.app.state.max_response_bytes == config.API_MAX_RESPONSE_BYTES == 64 * 1024  # type: ignore[attr-defined]


def test_evals_over_the_cap_leave_out_the_largest_payload_first(
    index_dir: Path, tmp_path: Path
) -> None:
    results = tmp_path / "results"
    results.mkdir()

    def envelope(name: str, payload: dict[str, object]) -> None:
        (results / name).write_text(
            json.dumps(
                {
                    "kind": "mutation",
                    "date": "2026-12-24",
                    "command": "python x.py",
                    "payload": payload,
                }
            ),
            encoding="utf-8",
        )

    envelope("a-small.json", {"good_total": 3})
    envelope("b-huge.json", {"rows": ["row " * 20] * 6000})
    with TestClient(create_app(index_dir, results_dir=results)) as c:
        r = c.get("/api/evals")
        assert r.status_code == 200 and len(r.content) <= config.API_MAX_RESPONSE_BYTES
        body = EvalsResponse.model_validate_json(r.content)
        assert body.truncated
        small, huge = body.files
        assert small.payload == {"good_total": 3} and not small.payload_omitted
        assert huge.payload == {} and huge.payload_omitted
        c.app.state.max_response_bytes = 120  # type: ignore[attr-defined]
        tiny = c.get("/api/evals")
        assert len(tiny.content) <= 120 or tiny.status_code == 503


def test_doc_over_the_cap_drops_trailing_passages(client: TestClient) -> None:
    full = DocResponse.model_validate_json(client.get("/api/doc/KB-029?role=compliance").content)
    assert len(full.passages) == 2 and not full.truncated
    size = len(client.get("/api/doc/KB-029?role=compliance").content)
    client.app.state.max_response_bytes = size - 1  # type: ignore[attr-defined]
    cut = DocResponse.model_validate_json(client.get("/api/doc/KB-029?role=compliance").content)
    assert cut.truncated and [p.passage_id for p in cut.passages] == [full.passages[0].passage_id]


# ------------------------------------------------------------------ verify cost
def test_verify_cost_on_a_corpus_the_size_of_the_real_one_is_small() -> None:
    """400 passages of about 170 words, and a 1,200-character quote made of the most common
    words: the nearest-passage search must stay well under the 10 s function limit."""
    import random

    rng = random.Random(7)
    vocab = ["the", "of", "and", "a", "to", "in", "is", "for", "door", "alarm"] + [
        f"w{i}" for i in range(600)
    ]
    weights = [30, 20, 15, 12, 10, 9, 8, 7, 6, 5] + [1] * 600
    chunks: list[Chunk] = []
    for i in range(400):
        text = " ".join(rng.choices(vocab, weights, k=170))
        chunks.append(
            Chunk(
                passage_id=f"p_{i:08x}",
                doc_id=f"KB-{i // 10:03d}",
                ordinal=i % 10,
                text=text,
                char_start=0,
                char_end=len(text),
                words=170,
                acl=("public",),
            )
        )
    index = cast(
        RoleIndex,
        SimpleNamespace(
            chunks=chunks, chunk_by_id={c.passage_id: c for c in chunks}, role="support"
        ),
    )
    quote = " ".join(rng.choices(vocab[:10], weights[:10], k=240))[:1200]
    start = time.perf_counter()
    corpus = VerifyCorpus.build(index)
    built = time.perf_counter() - start
    start = time.perf_counter()
    detail = verify_quote(corpus, quote, None)
    searched = time.perf_counter() - start
    assert detail is not None and detail.verdict == "not_found"
    assert detail.nearest_passage_id is not None
    assert built < 3.0 and searched < 3.0, (built, searched)


# ------------------------------------------------------------------ headers
GET_URLS = [
    "/api/roles",
    f"/api/search?q={QUERY}&role=support",
    "/api/search?q=zzqx+wibble&role=support",
    "/api/search?q=x&role=nobody",
    "/api/doc/KB-001?role=support",
    "/api/doc/KB-029?role=support",
    "/api/passage/p_00000000?role=support",
    "/api/evals",
    "/api/nope",
]


@pytest.mark.parametrize("url", GET_URLS)
def test_get_responses_carry_the_cache_control_header(client: TestClient, url: str) -> None:
    r = client.get(url)
    assert r.headers["cache-control"] == config.API_CACHE_CONTROL == "public, s-maxage=60"


def test_health_and_errors_that_must_not_be_cached(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/api/health").headers["cache-control"] == "no-store"
    with TestClient(create_app(tmp_path / "nothing")) as broken:
        r = broken.get("/api/search?q=door-open+alarm&role=support")
        assert r.status_code == 503 and r.headers["cache-control"] == "no-store"


def test_post_is_never_cacheable(client: TestClient) -> None:
    r = client.post("/api/verify", json={"role": "support", "quote": QUOTE})
    assert r.status_code == 200 and "cache-control" not in r.headers


def test_no_cookies_and_no_cors_headers_anywhere(client: TestClient) -> None:
    responses = [client.get(u, headers={"Origin": "https://evil.example"}) for u in GET_URLS]
    responses.append(client.get("/api/health", headers={"Origin": "https://evil.example"}))
    responses.append(
        client.post(
            "/api/verify",
            json={"role": "support", "quote": QUOTE},
            headers={"Origin": "https://evil.example"},
        )
    )
    preflight = client.options(
        "/api/search",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert preflight.status_code == 405
    responses.append(preflight)
    for r in responses:
        names = {k.lower() for k in r.headers}
        assert "set-cookie" not in names
        assert not any(n.startswith("access-control-") for n in names), r.request.url
        assert r.headers["x-content-type-options"] == "nosniff"


def test_every_4xx_body_is_an_api_error(client: TestClient) -> None:
    for url in ("/api/search?q=x&role=nobody", "/api/doc/KB-999?role=support", "/api/nope"):
        r = client.get(url)
        assert 400 <= r.status_code < 500
        assert ApiError.model_validate_json(r.content).error in ("bad_request", "not_found")
