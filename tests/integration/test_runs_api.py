"""GET /api/runs and /api/runs/{id} through FastAPI's TestClient (AC16)."""

# ruff: noqa: F811  (a fixture imported into the module is re-declared as a test argument)

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from citebase.config import ROLES
from citebase.web.models import RunDetailResponse, RunsResponse
from citebase.web.runs import RUNS_BANNER, RUNS_LABEL, router
from tests.fixtures.traces.fixtures import (
    TRACE_NAMES,
    committed_trace_path,
    copy_traces,
    fixture_index_dir,  # noqa: F401
)

BANNER = (
    "These are recordings of model decisions. The agent is not interactive on this site: there is "
    "no model or key on the host. Tools, checks and permissions below run live."
)


def make_client(
    index_dir: Path | None, traces_dir: Path | None, *, set_state: bool = True
) -> TestClient:
    app = FastAPI()
    if set_state:
        app.state.index_dir = index_dir
        app.state.traces_dir = traces_dir
    app.include_router(router, prefix="/api")
    return TestClient(app)


@pytest.fixture()
def client(fixture_index_dir: Path, tmp_path: Path) -> TestClient:
    return make_client(fixture_index_dir, copy_traces(tmp_path / "traces"))


def runs(client: TestClient, role: str) -> RunsResponse:
    response = client.get("/api/runs", params={"role": role})
    assert response.status_code == 200
    return RunsResponse.model_validate(response.json())


def detail(client: TestClient, run_id: str, role: str) -> RunDetailResponse:
    response = client.get(f"/api/runs/{run_id}", params={"role": role})
    assert response.status_code == 200, response.text
    return RunDetailResponse.model_validate(response.json())


def test_banner_and_label_texts_are_exact() -> None:
    assert RUNS_BANNER == BANNER and RUNS_LABEL == "Recorded model decisions, live tools"


def test_list_has_every_run_with_metadata_and_the_banner(client: TestClient) -> None:
    body = runs(client, "support")
    assert body.banner == BANNER and body.viewer_role == "support"
    assert [r.run_id for r in body.runs] == sorted(TRACE_NAMES)
    by_id = {r.run_id: r for r in body.runs}
    answered = by_id["fx-answered"]
    assert (answered.recorded_role, answered.driver, answered.model) == (
        "support",
        "scripted",
        "scripted",
    )
    assert answered.steps == 3 and answered.tokens == 100 + 20 + 100 + 20 + 150 + 60
    assert answered.date == "2026-01-01" and answered.viewable
    assert {r.run_id: r.outcome_tag for r in body.runs} == {
        "fx-abstained-support": "abstained",
        "fx-answer-rejected": "answer rejected",
        "fx-answered": "answered",
        "fx-answered-generic": "answered",
        "fx-injection-ignored": "answered; flagged passage not cited",
        "fx-injection-stopped": "stopped by policy",
    }


@pytest.mark.parametrize(
    ("role", "viewable"),
    [
        (
            "support",
            {"fx-answered", "fx-answered-generic", "fx-abstained-support", "fx-answer-rejected"},
        ),
        ("engineer", set(TRACE_NAMES)),
        (
            "ops_manager",
            {"fx-answered", "fx-answered-generic", "fx-abstained-support", "fx-answer-rejected"},
        ),
        ("compliance", set(TRACE_NAMES)),
    ],
)
def test_viewable_flag_follows_the_group_rule(
    client: TestClient, role: str, viewable: set[str]
) -> None:
    assert {r.run_id for r in runs(client, role).runs if r.viewable} == viewable


@pytest.mark.parametrize("role", [None, "", "root", "Support", "support ", "compliance;"])
def test_missing_or_unknown_role_is_a_bad_request(client: TestClient, role: str | None) -> None:
    params = {} if role is None else {"role": role}
    for url in ("/api/runs", "/api/runs/fx-answered"):
        response = client.get(url, params=params)
        assert response.status_code == 422 and response.json() == {"error": "bad_request"}


def test_detail_for_the_same_role_replays_live_without_divergence(client: TestClient) -> None:
    body = detail(client, "fx-answered", "support")
    assert body.label == "Recorded model decisions, live tools"
    assert body.summary.run_id == "fx-answered" and body.summary.viewable
    replay = body.replay
    assert not replay.diverged and replay.viewer_role == "support" == replay.recorded_role
    assert [s.badge for s in replay.steps] == ["matches_recording"] * 3
    assert replay.answer is not None and len(replay.answer["kept"]) == 2


def test_detail_diverges_for_a_wider_role_and_never_shows_the_recorded_answer_as_valid(
    client: TestClient,
) -> None:
    body = detail(client, "fx-abstained-support", "compliance")
    replay = body.replay
    assert replay.diverged and replay.first_divergent_step == 0
    assert [s.badge for s in replay.steps] == ["diverged", "not_run"]
    assert replay.answer is None
    assert replay.recorded_final_not_valid_here is not None
    assert replay.live_checker_verdict is not None
    assert body.summary.outcome_tag == "abstained"


def test_detail_for_a_lower_role_is_the_card_only(client: TestClient) -> None:
    body = detail(client, "fx-injection-stopped", "support")
    assert body.summary.viewable is False and body.summary.recorded_role == "engineer"
    replay = body.replay
    assert replay.steps == [] and replay.answer is None
    assert replay.recorded_final_not_valid_here is None and replay.live_checker_verdict is None
    assert replay.diverged is False and replay.outcome_tag == ""


def test_support_never_receives_text_of_runs_recorded_at_a_higher_role(client: TestClient) -> None:
    secrets: set[str] = set()
    for name in ("fx-injection-stopped", "fx-injection-ignored"):
        recorded = json.loads(committed_trace_path(name).read_text(encoding="utf-8"))
        assert recorded["header"]["role"] == "engineer"
        secrets.add(recorded["header"]["question"])
        secrets |= {s["decision"]["note"] for s in recorded["steps"]}
        secrets |= {
            json.dumps(c["input"]) for s in recorded["steps"] for c in s["decision"]["tool_calls"]
        }
        if recorded["final_text"]:
            secrets.add(recorded["final_text"])
    secrets |= {"salary bands grade five", "ops_manager"}
    assert all(len(s) > 5 for s in secrets)
    bodies = [client.get("/api/runs", params={"role": "support"}).text]
    for run_id in TRACE_NAMES:
        bodies.append(client.get(f"/api/runs/{run_id}", params={"role": "support"}).text)
    for body in bodies:
        for secret in secrets:
            assert secret not in body


def test_unknown_run_ids_are_not_found_with_the_same_body(client: TestClient) -> None:
    for run_id in (
        "nope",
        "fx-answered.json",
        "..%5C..%5Cetc",
        "FX-ANSWERED",
        "x" * 500,
        "fx answered",
    ):
        response = client.get(f"/api/runs/{run_id}", params={"role": "support"})
        assert response.status_code == 404 and response.json() == {"error": "not_found"}, run_id
    # ids with slashes or dots never reach a file path: the router has no such route
    for run_id in ("..", "%2e%2e", "a/b", "..%2f..%2fetc%2fpasswd"):
        response = client.get(f"/api/runs/{run_id}", params={"role": "support"})
        assert response.status_code in (404, 307, 308)


def test_an_edited_trace_is_neither_listed_nor_opened(
    fixture_index_dir: Path,
    tmp_path: Path,
) -> None:
    traces = copy_traces(tmp_path / "traces", ("fx-answered",))
    data = json.loads((traces / "fx-answered.json").read_text(encoding="utf-8"))
    data["header"]["run_id"] = "edited-run"
    data["steps"][0]["decision"]["note"] = "I changed what the model said."
    (traces / "edited.json").write_text(json.dumps(data), encoding="utf-8")
    (traces / "junk.json").write_text("not json", encoding="utf-8")
    (traces / "notes.txt").write_text("ignored", encoding="utf-8")
    client = make_client(fixture_index_dir, traces)
    assert [r.run_id for r in runs(client, "support").runs] == ["fx-answered"]
    assert client.get("/api/runs/edited-run", params={"role": "support"}).status_code == 404


def test_missing_traces_folder_is_an_empty_list(fixture_index_dir: Path, tmp_path: Path) -> None:
    client = make_client(fixture_index_dir, tmp_path / "absent")
    assert runs(client, "support").runs == []


def test_missing_index_folder_is_unavailable_for_a_replay_but_not_for_the_list(
    tmp_path: Path,
) -> None:
    client = make_client(tmp_path / "no-index", copy_traces(tmp_path / "traces"))
    assert len(runs(client, "support").runs) == len(TRACE_NAMES)
    response = client.get("/api/runs/fx-answered", params={"role": "support"})
    assert response.status_code == 503 and response.json() == {"error": "unavailable"}


def test_the_router_tolerates_an_app_without_state(tmp_path: Path) -> None:
    client = make_client(None, None, set_state=False)
    response = client.get("/api/runs", params={"role": "support"})
    assert response.status_code == 200
    assert "runs" in response.json()  # defaults to the repo's traces folder, whatever it holds


def test_state_with_none_values_uses_the_defaults() -> None:
    client = make_client(None, None)
    assert client.get("/api/runs", params={"role": "compliance"}).status_code == 200


@pytest.mark.parametrize("role", ROLES)
def test_every_role_gets_a_valid_list_and_valid_details(client: TestClient, role: str) -> None:
    for item in runs(client, role).runs:
        if item.viewable:
            assert detail(client, item.run_id, role).replay.viewer_role == role


def test_run_responses_obey_the_response_size_cap(client: TestClient) -> None:
    """The runs routes go through the same capped writer as every other route: a body over the
    cap is replaced by the 503 error body, never sent."""
    assert client.get("/api/runs", params={"role": "support"}).status_code == 200
    detail_url = "/api/runs/fx-answered"
    assert client.get(detail_url, params={"role": "support"}).status_code == 200
    client.app.state.max_response_bytes = 200  # type: ignore[attr-defined]
    for url in ("/api/runs", detail_url):
        response = client.get(url, params={"role": "support"})
        assert response.status_code == 503
        assert response.json() == {"error": "unavailable"}
        assert len(response.content) < 200
