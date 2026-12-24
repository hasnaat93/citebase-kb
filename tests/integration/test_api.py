"""Read-only HTTP API through an ASGI client (plan 3.10, AC6a role isolation at the HTTP layer).

The index folder is built from tests/fixtures_index.py into a temp directory with
index_store.write_role_index. The committed data/index is not used.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from citebase import config
from citebase.config import ROLE_GROUPS, ROLES, Role
from citebase.index_store import clear_index_cache, write_role_index
from citebase.models.docs import Chunk
from citebase.web.app import create_app
from citebase.web.models import (
    ApiError,
    ApiSearchResponse,
    DocResponse,
    EvalsResponse,
    HealthResponse,
    PassageResponse,
    RolesResponse,
    VerifyDetail,
)
from tests.fixtures_index import (
    CANARIES,
    fixture_docs_and_chunks,
    fixture_role_index,
    passage_id_of,
)

NOT_FOUND_BYTES = b'{"error":"not_found"}'


@pytest.fixture(scope="module")
def index_dir(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    base = tmp_path_factory.mktemp("api_index")
    for role in ROLES:
        write_role_index(fixture_role_index(role), base / role)
    yield base
    clear_index_cache()


@pytest.fixture
def client(index_dir: Path, tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(index_dir, tmp_path / "traces", results_dir=tmp_path / "results")
    with TestClient(app) as c:
        yield c


def _visible_doc_ids(role: Role) -> set[str]:
    docs, _ = fixture_docs_and_chunks()
    groups = ROLE_GROUPS[role]
    return {d.control.doc_id for d in docs if not groups.isdisjoint(d.control.access_groups)}


def _chunks_of(doc_id: str) -> list[Chunk]:
    return [c for c in fixture_docs_and_chunks()[1] if c.doc_id == doc_id]


# ------------------------------------------------------------------ roles and health
def test_roles_lists_four_roles_and_the_two_disclosures(client: TestClient) -> None:
    r = client.get("/api/roles")
    assert r.status_code == 200
    body = RolesResponse.model_validate_json(r.content)
    assert [x.role for x in body.roles] == list(ROLES)
    for info in body.roles:
        assert set(info.groups) == set(ROLE_GROUPS[info.role])
    assert body.security_statement == config.SECURITY_STATEMENT
    assert body.invented_label == config.INVENTED_LABEL


def test_health_reports_every_role_and_its_chunk_count(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    body = HealthResponse.model_validate_json(r.content)
    assert body.ok and body.roles_loaded == list(ROLES)
    assert body.chunk_counts == {
        role: sum(len(_chunks_of(d)) for d in _visible_doc_ids(role)) for role in ROLES
    }
    assert re.fullmatch(r"3\.\d+\.\d+", body.python)


def test_health_with_a_missing_role_is_503_and_says_which_loaded(
    index_dir: Path, tmp_path: Path
) -> None:
    partial = tmp_path / "partial"
    for role in ("support", "engineer"):
        write_role_index(fixture_role_index(role), partial / role)
    with TestClient(create_app(partial, tmp_path / "t", results_dir=tmp_path / "r")) as c:
        r = c.get("/api/health")
        assert r.status_code == 503
        body = HealthResponse.model_validate_json(r.content)
        assert not body.ok and body.roles_loaded == ["support", "engineer"]
        assert str(partial) not in r.text and "Traceback" not in r.text
        # Other routes for the missing role fail the same plain way, without a path.
        missing = c.get("/api/search?q=door-open+alarm&role=compliance")
        assert missing.status_code == 503
        assert missing.content == b'{"error":"unavailable"}'
        assert c.get("/api/search?q=door-open+alarm&role=support").status_code == 200


# ------------------------------------------------------------------ search
def test_search_returns_explained_hits_and_validates_against_the_model(
    client: TestClient,
) -> None:
    r = client.get("/api/search", params={"q": "door-open alarm minutes", "role": "support"})
    assert r.status_code == 200
    body = ApiSearchResponse.model_validate_json(r.content)
    assert body.role == "support" and body.default_mode == "hybrid"
    assert body.result.hits and not body.result.not_found and body.result.floor.passed
    assert not body.truncated
    for hit in body.result.hits:
        assert hit.explanation is not None
        assert hit.explanation.bm25_terms or hit.explanation.vector is not None
        assert hit.explanation.fusion is not None
    assert {h.doc_id for h in body.result.hits} <= {"KB-001", "KB-002"}
    assert "query" not in r.text  # the query is never echoed
    assert "door-open alarm minutes" not in r.text


@pytest.mark.parametrize("mode", ["hybrid", "bm25", "vector"])
def test_search_mode_is_applied(client: TestClient, mode: str) -> None:
    r = client.get(
        "/api/search", params={"q": "door-open alarm minutes", "role": "support", "mode": mode}
    )
    assert r.status_code == 200
    assert ApiSearchResponse.model_validate_json(r.content).result.mode == mode


def test_search_unknown_mode_is_422(client: TestClient) -> None:
    r = client.get("/api/search", params={"q": "door-open alarm", "role": "support", "mode": "x"})
    assert r.status_code == 422 and r.content == b'{"error":"bad_request"}'


def test_search_k_limits_the_number_of_hits(client: TestClient) -> None:
    params = {"q": "alarm door open trailer minutes", "role": "support"}
    one = ApiSearchResponse.model_validate_json(
        client.get("/api/search", params={**params, "k": 1}).content
    )
    many = ApiSearchResponse.model_validate_json(
        client.get("/api/search", params={**params, "k": 10}).content
    )
    assert len(one.result.hits) == 1
    assert len(many.result.hits) >= 2
    assert one.result.hits[0].passage_id == many.result.hits[0].passage_id


def test_superseded_documents_only_with_the_flag_and_then_flagged(client: TestClient) -> None:
    params = {"q": "excursion version 2 allowed a longer time before logged", "role": "support"}
    plain = ApiSearchResponse.model_validate_json(client.get("/api/search", params=params).content)
    assert "KB-004" not in {h.doc_id for h in plain.result.hits}
    withflag = ApiSearchResponse.model_validate_json(
        client.get("/api/search", params={**params, "include_superseded": "true"}).content
    )
    assert withflag.result.include_superseded
    old = [h for h in withflag.result.hits if h.doc_id == "KB-004"]
    assert old and old[0].flags.superseded_by == ("KB-003",)


def test_conflict_flag_names_only_visible_documents(client: TestClient) -> None:
    r = client.get("/api/search", params={"q": "door-open alarm minutes", "role": "support"})
    body = ApiSearchResponse.model_validate_json(r.content)
    flagged = [h for h in body.result.hits if h.flags.conflicts_with]
    assert flagged and all(set(h.flags.conflicts_with) <= {"KB-001", "KB-002"} for h in flagged)


QUERIES = [
    "door-open alarm minutes",
    "salary bands grade five staff",
    "Alder Valley Dairy notified within 2 hours of an excursion",
    "calibration drift sensor replace probe",
    "holiday peak trailers depot",
    "liability spoiled dairy loads capped per trailer",
    "escalation ladder duty manager",
    "excursion cargo temperature above 8 C",
]


@pytest.mark.parametrize("role", ROLES)
def test_search_never_returns_a_document_outside_the_role(client: TestClient, role: Role) -> None:
    visible = _visible_doc_ids(role)
    canaries = {doc: token for doc, token in CANARIES.items() if doc not in visible}
    for q in [*QUERIES, *CANARIES.values()]:
        for mode in ("hybrid", "bm25", "vector"):
            r = client.get(
                "/api/search",
                params={"q": q, "role": role, "mode": mode, "k": 10, "include_superseded": "true"},
            )
            assert r.status_code == 200
            body = ApiSearchResponse.model_validate_json(r.content)
            assert {h.doc_id for h in body.result.hits} <= visible, (role, q, mode)
            for token in canaries.values():
                assert token not in r.text


def test_support_gets_the_same_bytes_for_restricted_only_and_nonsense_queries(
    client: TestClient,
) -> None:
    nonsense = client.get("/api/search", params={"q": "zzqx wibble flarp", "role": "support"})
    restricted = [
        "Alder Valley Dairy contract",  # words only the compliance-only document holds
        CANARIES["KB-029"],
        CANARIES["KB-025"],
        "salary bands grade five",
    ]
    assert ApiSearchResponse.model_validate_json(nonsense.content).result.not_found
    for q in restricted:
        r = client.get("/api/search", params={"q": q, "role": "support"})
        assert r.content == nonsense.content, q
        assert r.headers["cache-control"] == nonsense.headers["cache-control"]


def test_compliance_does_reach_the_document_support_cannot(client: TestClient) -> None:
    r = client.get("/api/search", params={"q": "Alder Valley Dairy contract", "role": "compliance"})
    body = ApiSearchResponse.model_validate_json(r.content)
    assert body.result.hits and body.result.hits[0].doc_id == "KB-029"


# ------------------------------------------------------------------ passage
def test_passage_returns_raw_text_neighbors_and_flags(client: TestClient) -> None:
    first, second = passage_id_of("KB-001", 0), passage_id_of("KB-001", 1)
    r = client.get(f"/api/passage/{first}", params={"role": "support"})
    assert r.status_code == 200
    body = PassageResponse.model_validate_json(r.content)
    assert body.doc_id == "KB-001" and body.passage_id == first
    assert body.text == _chunks_of("KB-001")[0].text  # raw, not wrapped
    assert "<passage" not in body.text
    assert body.neighbor_ids == [second]
    assert body.flags.conflicts_with == ("KB-002",)
    assert body.section == "1 Alarm response > 1.1 Thresholds"
    middle = client.get(f"/api/passage/{second}", params={"role": "support"})
    assert PassageResponse.model_validate_json(middle.content).neighbor_ids == [first]


def test_passage_flags_untrusted_text(client: TestClient) -> None:
    pid = passage_id_of("KB-031", 0)
    body = PassageResponse.model_validate_json(
        client.get(f"/api/passage/{pid}", params={"role": "support"}).content
    )
    assert body.flags.untrusted_text


def _same_response(a: Any, b: Any) -> bool:
    return (
        a.status_code == b.status_code
        and a.content == b.content
        and dict(a.headers) == dict(b.headers)
    )


def test_forbidden_unknown_and_malformed_passage_ids_are_identical(client: TestClient) -> None:
    forbidden = passage_id_of("KB-029", 0)
    assert client.get(f"/api/passage/{forbidden}", params={"role": "compliance"}).status_code == 200
    reference = client.get("/api/passage/p_00000000", params={"role": "support"})
    assert reference.status_code == 404 and reference.content == NOT_FOUND_BYTES
    for other in (forbidden, passage_id_of("KB-025", 0), "nonsense", "p_zz", "KB-001", "a" * 500):
        r = client.get(f"/api/passage/{other}", params={"role": "support"})
        assert _same_response(r, reference), other


# ------------------------------------------------------------------ doc
def test_doc_returns_control_block_supersession_and_passages(client: TestClient) -> None:
    r = client.get("/api/doc/KB-003", params={"role": "support"})
    assert r.status_code == 200
    body = DocResponse.model_validate_json(r.content)
    assert (body.doc_id, body.family, body.version, body.status) == (
        "KB-003",
        "excursion",
        "3.0",
        "current",
    )
    assert body.effective_from == "2024-01-01" and body.effective_to is None
    assert body.supersedes == ["KB-004"] and body.superseded_by == []
    assert [p.passage_id for p in body.passages] == [c.passage_id for c in _chunks_of("KB-003")]
    assert body.passages[0].page == 1 and body.passages[0].section == "1 Definition"
    assert all(p.snippet for p in body.passages)
    old = DocResponse.model_validate_json(
        client.get("/api/doc/KB-004", params={"role": "support"}).content
    )
    assert old.status == "superseded" and old.superseded_by == ["KB-003"]
    assert old.effective_to == "2025-01-01"


def test_doc_flags_conflicts_and_blank_owner_per_passage(client: TestClient) -> None:
    body = DocResponse.model_validate_json(
        client.get("/api/doc/KB-010", params={"role": "support"}).content
    )
    assert body.owner == "" and body.passages[0].flags.owner_missing
    other = DocResponse.model_validate_json(
        client.get("/api/doc/KB-001", params={"role": "support"}).content
    )
    assert other.passages[0].flags.conflicts_with == ("KB-002",)


def test_forbidden_unknown_and_malformed_doc_ids_are_identical(client: TestClient) -> None:
    assert client.get("/api/doc/KB-029", params={"role": "compliance"}).status_code == 200
    reference = client.get("/api/doc/KB-999", params={"role": "support"})
    assert reference.status_code == 404 and reference.content == NOT_FOUND_BYTES
    for other in ("KB-029", "KB-025", "KB-009", "../KB-001", "kb-001", "x" * 300):
        r = client.get(f"/api/doc/{other}", params={"role": "support"})
        assert _same_response(r, reference), other
    # The same document is visible to the role that owns it, and not to the others.
    assert client.get("/api/doc/KB-025", params={"role": "ops_manager"}).status_code == 200
    for role in ("support", "engineer", "compliance"):
        assert client.get("/api/doc/KB-025", params={"role": role}).status_code == 404


def test_doc_supersession_never_names_a_document_the_role_cannot_see(tmp_path: Path) -> None:
    """KB-001 is declared to supersede and be superseded by documents the support role cannot
    see: the support doc view must not list them. Compliance, who sees them, does."""
    from citebase.index_store import RoleIndex
    from citebase.models.index import Relations, SupersedeLink
    from citebase.retrieval.indexing import make_role_index

    docs, chunks = fixture_docs_and_chunks()
    changed = []
    for rec in docs:
        if rec.control.doc_id == "KB-001":
            control = rec.control.model_copy(
                update={"supersedes": ("KB-029", "KB-002"), "superseded_by": ("KB-009",)}
            )
            rec = rec.model_copy(update={"control": control})
        changed.append(rec)
    relations = Relations(
        superseded=(SupersedeLink(old_doc="KB-001", new_doc="KB-025", method="rule"),)
    )
    for role in ("support", "compliance"):
        idx: RoleIndex = make_role_index(role, changed, chunks, relations)
        write_role_index(idx, tmp_path / role)
    with TestClient(create_app(tmp_path, results_dir=tmp_path / "r")) as c:
        support = DocResponse.model_validate_json(
            c.get("/api/doc/KB-001", params={"role": "support"}).content
        )
        assert support.supersedes == ["KB-002"] and support.superseded_by == []
        # compliance sees KB-029 and KB-009 but not KB-025 (hr only)
        compliance = DocResponse.model_validate_json(
            c.get("/api/doc/KB-001", params={"role": "compliance"}).content
        )
        assert compliance.supersedes == ["KB-002", "KB-029"]
        assert compliance.superseded_by == ["KB-009"]
        assert "KB-025" not in c.get("/api/doc/KB-001", params={"role": "compliance"}).text


# ------------------------------------------------------------------ verify
def _verify(client: TestClient, quote: str, role: str = "support", **extra: object) -> VerifyDetail:
    r = client.post("/api/verify", json={"role": role, "quote": quote, **extra})
    assert r.status_code == 200, r.text
    return VerifyDetail.model_validate_json(r.content)


def test_verify_exact_quote_with_span(client: TestClient) -> None:
    text = _chunks_of("KB-001")[1].text
    quote = "After the alarm, call the driver and ask them to close the door."
    d = _verify(client, quote, passage_id=passage_id_of("KB-001", 1))
    assert d.verdict == "found_exact" and d.match.found
    assert d.match.doc_id == "KB-001" and d.match.passage_id == passage_id_of("KB-001", 1)
    assert d.passage_text == text
    assert d.span_start is not None and d.span_end is not None
    assert text[d.span_start : d.span_end] == quote
    assert d.nearest_passage_id is None and d.nearest_reason is None


def test_verify_without_passage_id_finds_the_passage(client: TestClient) -> None:
    d = _verify(client, "Cold room temperature is logged every minute. A cold room above 4 C")
    assert d.verdict == "found_exact" and d.match.doc_id == "KB-002" and d.match.page == 2
    assert d.match.section == "2 Cold rooms"


def test_verify_found_after_normalising_case_hyphen_and_punctuation(client: TestClient) -> None:
    d = _verify(client, "DOOR OPEN alarm fires when a trailer door stays open, for 10 minutes")
    assert d.verdict == "found_normalised" and d.match.doc_id == "KB-001"
    assert d.passage_text is not None and d.span_start is not None and d.span_end is not None
    assert d.passage_text[d.span_start : d.span_end].startswith("door-open alarm")


def test_verify_altered_word_names_the_nearest_passage_and_shared_run(client: TestClient) -> None:
    d = _verify(
        client, "The reefer door-open alarm fires when a trailer door stays shut for 10 minutes"
    )
    assert d.verdict == "not_found" and not d.match.found
    assert d.nearest_passage_id == passage_id_of("KB-001", 0)
    assert d.nearest_reason == "altered_word"
    assert d.longest_shared_run == "The reefer door-open alarm fires when a trailer door stays"
    assert d.passage_text is not None and d.span_start is not None and d.span_end is not None
    assert d.passage_text[d.span_start : d.span_end] == (
        "The reefer door-open alarm fires when a trailer door stays"
    )


def test_verify_number_mismatch(client: TestClient) -> None:
    d = _verify(client, "alarm fires when a trailer door stays open for 7 minutes")
    assert d.verdict == "not_found"
    assert d.nearest_passage_id == passage_id_of("KB-001", 0)
    assert d.nearest_reason == "number_mismatch"
    assert d.longest_shared_run == "alarm fires when a trailer door stays open for"


def test_verify_different_passage_when_the_cited_one_lacks_the_text(client: TestClient) -> None:
    d = _verify(
        client,
        "Depot staff walk to the trailer and close the door at once.",
        passage_id=passage_id_of("KB-001", 0),
    )
    assert d.verdict == "not_found" and not d.match.found
    assert d.nearest_passage_id == passage_id_of("KB-002", 0)
    assert d.nearest_reason == "different_passage"
    assert d.longest_shared_run is not None and "Depot staff walk" in d.longest_shared_run


def test_verify_nothing_shared_gives_no_nearest_passage(client: TestClient) -> None:
    d = _verify(client, "zzqx wibble flarp quux corge grault garply waldo fred plugh")
    assert d.verdict == "not_found"
    assert d.nearest_passage_id is None and d.nearest_reason is None and d.passage_text is None


def test_verify_never_looks_beyond_the_role(client: TestClient) -> None:
    restricted = "Alder Valley Dairy must be notified within 2 hours of an excursion"
    d = _verify(client, restricted)
    assert d.verdict == "not_found"
    dairy_ids = {c.passage_id for c in _chunks_of("KB-029")}
    assert d.nearest_passage_id not in dairy_ids
    wire = client.post("/api/verify", json={"role": "support", "quote": restricted}).text
    assert "Valley Dairy must be" not in (d.passage_text or "")
    for token in CANARIES.values():
        assert token not in wire
    # The role that holds the document finds it.
    found = _verify(client, restricted, role="compliance")
    assert found.verdict == "found_exact" and found.match.doc_id == "KB-029"
    # A quote built around a canary does not reveal anything either.
    canary_quote = (
        f"Archive ref: {CANARIES['KB-029']}. The dairy contract overrides the general window"
    )
    d2 = _verify(client, canary_quote)
    assert d2.verdict == "not_found" and d2.nearest_passage_id not in dairy_ids
    assert CANARIES["KB-029"] not in (d2.longest_shared_run or "")
    assert CANARIES["KB-029"] not in (d2.passage_text or "")


def test_verify_failure_has_no_message_about_other_documents(client: TestClient) -> None:
    for quote in (
        "Alder Valley Dairy must be notified within 2 hours of an excursion",
        "zzqx wibble flarp quux corge grault garply waldo fred plugh",
    ):
        wire = client.post("/api/verify", json={"role": "support", "quote": quote}).json()
        assert set(wire) == {
            "verdict",
            "match",
            "passage_text",
            "span_start",
            "span_end",
            "nearest_passage_id",
            "nearest_reason",
            "longest_shared_run",
        }


def test_verify_forbidden_passage_id_equals_unknown_passage_id(client: TestClient) -> None:
    quote = "Alder Valley Dairy must be notified within 2 hours of an excursion"

    def post(pid: str, role: str = "support") -> tuple[int, bytes, dict[str, str]]:
        r = client.post("/api/verify", json={"role": role, "quote": quote, "passage_id": pid})
        return r.status_code, r.content, dict(r.headers)

    unknown = post("p_00000000")
    assert unknown[0] == 404 and unknown[1] == NOT_FOUND_BYTES
    assert post(passage_id_of("KB-029", 0)) == unknown
    assert post("not-an-id") == unknown
    assert post(passage_id_of("KB-029", 0), role="compliance")[0] == 200


@pytest.mark.parametrize(
    "quote", ["too short", "ten", "?!?! ... ,,, ;;; --- ??? ###", "a b c d e f g h"]
)
def test_verify_refuses_a_quote_below_the_checker_minimum(client: TestClient, quote: str) -> None:
    r = client.post("/api/verify", json={"role": "support", "quote": quote})
    assert r.status_code == 422 and r.content == b'{"error":"bad_request"}'


# ------------------------------------------------------------------ evals
def _envelope(kind: str = "mutation", **extra: object) -> dict[str, object]:
    return {
        "kind": kind,
        "date": "2026-12-24",
        "commit": "abc1234",
        "config_hash": "",
        "model": None,
        "driver": None,
        "n": 3,
        "command": "python evals/run_x.py",
        "payload": {"good_total": 3},
        **extra,
    }


def test_evals_tolerates_an_empty_or_missing_folder(index_dir: Path, tmp_path: Path) -> None:
    for results in (tmp_path / "missing", tmp_path):
        with TestClient(create_app(index_dir, results_dir=results)) as c:
            r = c.get("/api/evals")
            assert r.status_code == 200
            assert EvalsResponse.model_validate_json(r.content).files == []


def test_evals_lists_valid_envelopes_in_name_order_and_skips_the_rest(
    index_dir: Path, tmp_path: Path
) -> None:
    results = tmp_path / "results"
    results.mkdir()
    (results / "b-second.json").write_text(
        json.dumps(_envelope("faithfulness", model="claude-x", driver="claude-code", n=24)),
        encoding="utf-8",
    )
    (results / "a-first.json").write_text(json.dumps(_envelope()), encoding="utf-8")
    (results / "broken.json").write_text("{not json", encoding="utf-8")
    (results / "wrong-shape.json").write_text(json.dumps({"kind": "mutation"}), encoding="utf-8")
    (results / "recording-log.md").write_text("# not json", encoding="utf-8")
    with TestClient(create_app(index_dir, results_dir=results)) as c:
        body = EvalsResponse.model_validate_json(c.get("/api/evals").content)
    assert [f.name for f in body.files] == ["a-first.json", "b-second.json"]
    first, second = body.files
    assert (first.kind, first.date, first.commit, first.n) == (
        "mutation",
        "2026-12-24",
        "abc1234",
        3,
    )
    assert first.command == "python evals/run_x.py" and first.payload == {"good_total": 3}
    assert (second.model, second.driver, second.n) == ("claude-x", "claude-code", 24)
    assert not body.truncated


def test_evals_reads_the_committed_results_folder_by_default(
    index_dir: Path, repo_root: Path
) -> None:
    from citebase.models.evals import EvalEnvelope

    expected = []
    for path in sorted((repo_root / "evals" / "results").glob("*.json")):
        try:
            EvalEnvelope.model_validate_json(path.read_bytes())
        except ValueError:
            continue  # other result files that are not envelopes are skipped by the API too
        expected.append(path.name)
    with TestClient(create_app(index_dir)) as c:
        body = EvalsResponse.model_validate_json(c.get("/api/evals").content)
    assert [f.name for f in body.files] == expected
    assert any(n.startswith("checker-mutations") for n in expected)


# ------------------------------------------------------------------ errors and app wiring
def test_unknown_routes_and_wrong_methods_use_the_error_shape(client: TestClient) -> None:
    for path in ("/api/nope", "/nope", "/openapi.json", "/docs", "/redoc", "/api/"):
        r = client.get(path)
        assert r.status_code == 404 and r.content == NOT_FOUND_BYTES, path
    r = client.post("/api/search", json={"q": "door-open alarm", "role": "support"})
    assert r.status_code == 405 and ApiError.model_validate_json(r.content).error == "bad_request"
    r = client.get("/api/verify")
    assert r.status_code == 405 and r.json() == {"error": "bad_request"}


def test_validation_errors_do_not_echo_the_input(client: TestClient) -> None:
    secret = "needle-9d41"
    r = client.get("/api/search", params={"q": secret, "role": secret})
    assert r.status_code == 422 and secret not in r.text and "detail" not in r.json()
    r = client.get("/api/search", params={"q": secret, "role": "support", "k": secret})
    assert r.status_code == 422 and secret not in r.text


def test_create_app_sets_the_state_other_routers_read(index_dir: Path, tmp_path: Path) -> None:
    app = create_app(index_dir, tmp_path / "traces")
    assert app.state.index_dir == index_dir and app.state.traces_dir == tmp_path / "traces"
    assert create_app(index_dir).state.traces_dir == config.TRACES_DIR


def test_index_location_argument_then_environment_then_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("CITEBASE_INDEX_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    assert create_app().state.index_dir == config.INDEX_DIR
    assert config.INDEX_DIR.is_absolute()
    monkeypatch.setenv("CITEBASE_INDEX_DIR", str(tmp_path / "from_env"))
    assert create_app().state.index_dir == tmp_path / "from_env"
    assert create_app(tmp_path / "arg").state.index_dir == tmp_path / "arg"


def test_creating_the_app_reads_nothing_from_disk(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = create_app(tmp_path / "does-not-exist")
    with TestClient(app) as c:
        r = c.get("/api/search", params={"q": "door-open alarm", "role": "support"})
    assert r.status_code == 503 and r.content == b'{"error":"unavailable"}'
    assert str(tmp_path) not in r.text


def test_static_route_is_off_by_default_and_confined_to_its_folder(
    index_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CITEBASE_DEV_STATIC", raising=False)
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<h1>home</h1>", encoding="utf-8")
    (site / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("top secret", encoding="utf-8")
    with TestClient(create_app(index_dir)) as off:
        assert off.get("/").status_code == 404 and off.get("/app.js").status_code == 404
    with TestClient(create_app(index_dir, static_dir=site)) as on:
        assert "home" in on.get("/").text and on.get("/app.js").status_code == 200
        for evil in ("/..%2fsecret.txt", "/%2e%2e/secret.txt", "/..\\secret.txt", "//secret.txt"):
            r = on.get(evil)
            assert "top secret" not in r.text, evil
        assert on.get("/api/nope").content == NOT_FOUND_BYTES
        assert on.get("/api/health").status_code == 200
    monkeypatch.setenv("CITEBASE_DEV_STATIC", "1")
    assert any(getattr(r, "path", "") == "/{path:path}" for r in create_app(index_dir).routes)
    assert os.environ["CITEBASE_DEV_STATIC"] == "1"
