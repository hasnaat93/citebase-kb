"""The search response shows the passage a hit conflicts with, from the caller's own role index."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from citebase import config
from citebase.config import ROLES, Role
from citebase.index_store import load_role_index
from citebase.web.app import create_app
from citebase.web.models import ApiSearchResponse

SCENARIO = (
    "Does an 8 minute door-open alarm count as a temperature excursion, "
    "and must the customer be notified?"
)


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    base = tmp_path_factory.mktemp("conflicts")
    return TestClient(create_app(config.INDEX_DIR, base / "traces", results_dir=base / "results"))


def search(client: TestClient, query: str, role: Role) -> ApiSearchResponse:
    r = client.get("/api/search", params={"q": query, "role": role})
    assert r.status_code == 200
    return ApiSearchResponse.model_validate(r.json())


def test_the_headline_scenario_shows_both_thresholds(client: TestClient) -> None:
    body = search(client, SCENARIO, "support")
    flagged = [h for h in body.result.hits if h.flags.conflicts_with]
    assert flagged, "the door-open alarm passage carries a conflict flag"
    assert [c.hit_passage_id for c in body.conflicts] == [h.passage_id for h in flagged]
    other = body.conflicts[0]
    assert other.doc_id in flagged[0].flags.conflicts_with
    assert other.snippet and not other.in_results
    assert [(d.a, d.b) for d in other.differing] == [("10 min", "7 min")]


@pytest.mark.parametrize("role", ROLES)
def test_a_conflicting_passage_is_always_one_of_the_callers_own(
    client: TestClient, role: Role
) -> None:
    index = load_role_index(role)
    queries = [SCENARIO, "door-open alarm", "retention", "telemetry API version 1 sunset"]
    for query in queries:
        body = search(client, query, role)
        assert len(body.conflicts) <= 3
        for c in body.conflicts:
            assert c.passage_id in index.chunk_by_id and c.doc_id in index.docs
            assert index.chunk_by_id[c.passage_id].doc_id == c.doc_id
            assert c.hit_passage_id in {h.passage_id for h in body.result.hits}


def test_no_conflict_entries_without_hits(client: TestClient) -> None:
    body = search(client, "zzqx vvkp", "support")
    assert body.result.not_found and body.conflicts == []
