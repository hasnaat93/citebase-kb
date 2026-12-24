"""Routes for /api/runs (plan 4, AC16). Owner: agent-core worker. The app includes `router`.

GET /runs?role=<role>        the recorded runs, with a flag saying whether this role may open them
GET /runs/{run_id}?role=...  one run, replayed live for that role (honest replay, agent.replay)

No retrieval logic lives here. Rules (tested):

* The folders come from request.app.state.index_dir and traces_dir (either may be missing or
  None, then the config defaults apply).
* A run id is only ever looked up in a dict built from the trace files' own headers. It is never
  joined into a path.
* A trace that fails its hash check (edited) is left out of the list and cannot be opened; it is
  logged. A missing traces folder is an empty list.
* A run recorded at a role whose groups the viewer lacks is listed with viewable=false (card:
  title, recorded role, outcome tag, date, model, driver, steps, tokens). Opening it returns that
  card with an empty replay: no steps, no final answer, no verdict. Nothing the model said is in
  the response.
* Errors use web.models.ApiError: 404 not_found for an unknown run id, 422 bad_request for an
  unknown or missing role, 503 unavailable when an index folder is missing.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from citebase import config
from citebase.agent.replay import can_view, outcome_tag, replay_run
from citebase.agent.trace import load_trace
from citebase.config import ROLES, Role
from citebase.models.agent import ReplayResult, Trace
from citebase.web.models import ApiError, RunDetailResponse, RunsResponse, RunSummary

__all__ = ["router", "RUNS_BANNER", "RUNS_LABEL"]

RUNS_BANNER = (
    "These are recordings of model decisions. The agent is not interactive on this site: "
    "there is no model or key on the host. Tools, checks and permissions below run live."
)
RUNS_LABEL = "Recorded model decisions, live tools"

log = logging.getLogger(__name__)
router = APIRouter()


def _respond(model: BaseModel, status: int = 200) -> JSONResponse:
    return JSONResponse(status_code=status, content=model.model_dump(mode="json"))


def _error(status: int, error: Literal["not_found", "bad_request", "unavailable"]) -> JSONResponse:
    return _respond(ApiError(error=error), status)


def _folders(request: Request) -> tuple[Path | None, Path]:
    state = request.app.state
    index_dir = getattr(state, "index_dir", None)
    traces_dir = getattr(state, "traces_dir", None)
    return (
        Path(index_dir) if index_dir else None,
        Path(traces_dir) if traces_dir else config.TRACES_DIR,
    )


def _viewer(role: str | None) -> Role | None:
    for known in ROLES:
        if role == known:
            return known
    return None


def _load_traces(traces_dir: Path) -> dict[str, Trace]:
    """run_id -> trace, for every trace file that loads and verifies."""
    found: dict[str, Trace] = {}
    if not traces_dir.is_dir():
        return found
    for path in sorted(traces_dir.glob("*.json")):
        try:
            trace = load_trace(path)
        except (ValueError, OSError) as exc:
            log.warning("trace %s is not served: %s", path.name, type(exc).__name__)
            continue
        found.setdefault(trace.header.run_id, trace)
    return found


def _summary(trace: Trace, viewer: Role, index_dir: Path | None) -> RunSummary:
    usage = trace.header.usage
    return RunSummary(
        run_id=trace.header.run_id,
        title=trace.header.title,
        recorded_role=trace.header.role,
        viewable=can_view(viewer, trace.header.role),
        outcome_tag=outcome_tag(trace, index_dir),
        date=trace.header.date,
        model=trace.header.model,
        driver=trace.header.driver,
        steps=trace.header.steps,
        tokens=usage.input_tokens + usage.output_tokens,
    )


@router.get("/runs", response_model=None)
def list_runs(request: Request, role: str | None = None) -> JSONResponse:
    viewer = _viewer(role)
    if viewer is None:
        return _error(422, "bad_request")
    index_dir, traces_dir = _folders(request)
    traces = sorted(_load_traces(traces_dir).values(), key=lambda t: t.header.run_id)
    return _respond(
        RunsResponse(
            viewer_role=viewer,
            runs=[_summary(t, viewer, index_dir) for t in traces],
            banner=RUNS_BANNER,
        )
    )


@router.get("/runs/{run_id}", response_model=None)
def run_detail(request: Request, run_id: str, role: str | None = None) -> JSONResponse:
    viewer = _viewer(role)
    if viewer is None:
        return _error(422, "bad_request")
    index_dir, traces_dir = _folders(request)
    trace = _load_traces(traces_dir).get(run_id)
    if trace is None:
        return _error(404, "not_found")
    try:
        summary = _summary(trace, viewer, index_dir)
        if summary.viewable:
            replay = replay_run(trace, viewer, index_dir)
        else:
            replay = ReplayResult(
                run_id=trace.header.run_id,
                viewer_role=viewer,
                recorded_role=trace.header.role,
                steps=[],
                diverged=False,
            )
    except (OSError, ValueError):
        return _error(503, "unavailable")
    return _respond(RunDetailResponse(summary=summary, label=RUNS_LABEL, replay=replay))
