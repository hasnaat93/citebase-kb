"""A viewer never receives a run recorded at a role whose groups the viewer lacks (plan 4, 7)."""

# ruff: noqa: F811  (a fixture imported into the module is re-declared as a test argument)

from __future__ import annotations

from pathlib import Path

import pytest

from citebase.agent import replay as replay_module
from citebase.agent.replay import ReplayNotAllowed, can_view, replay_run
from citebase.agent.trace import load_trace, with_hash
from citebase.config import ROLE_GROUPS, ROLES, Role
from citebase.models.agent import Trace
from tests.fixtures.traces.fixtures import (
    committed_trace_path,
    fixture_index_dir,  # noqa: F401
)

ALLOWED: dict[Role, set[Role]] = {
    "support": {"support"},
    "engineer": {"support", "engineer"},
    "ops_manager": {"support", "ops_manager"},
    "compliance": {"support", "engineer", "compliance"},
}


def recorded_as(role: Role) -> Trace:
    base = load_trace(committed_trace_path("fx-answered-generic"))
    header = base.header.model_copy(update={"role": role})
    return with_hash(base.model_copy(update={"header": header}))


@pytest.mark.parametrize("viewer", ROLES)
@pytest.mark.parametrize("recorded", ROLES)
def test_can_view_follows_the_group_subset_rule(viewer: Role, recorded: Role) -> None:
    expected = ROLE_GROUPS[recorded] <= ROLE_GROUPS[viewer]
    assert can_view(viewer, recorded) is expected
    assert expected is (recorded in ALLOWED[viewer])  # the table written out by hand


def test_engineer_and_ops_manager_are_incomparable_and_compliance_lacks_hr() -> None:
    assert not can_view("engineer", "ops_manager") and not can_view("ops_manager", "engineer")
    assert not can_view("compliance", "ops_manager")
    assert can_view("compliance", "engineer")


@pytest.mark.parametrize("viewer", ROLES)
@pytest.mark.parametrize("recorded", ROLES)
def test_replay_either_runs_for_the_viewer_or_refuses(
    viewer: Role,
    recorded: Role,
    fixture_index_dir: Path,
) -> None:
    trace = recorded_as(recorded)
    if recorded in ALLOWED[viewer]:
        result = replay_run(trace, viewer, fixture_index_dir)
        assert result.viewer_role == viewer and result.recorded_role == recorded
    else:
        with pytest.raises(ReplayNotAllowed):
            replay_run(trace, viewer, fixture_index_dir)


def test_support_viewer_gets_nothing_from_runs_recorded_higher(
    fixture_index_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The refusal comes before an index is loaded and before any tool runs, so nothing of the
    recording (its question, decisions or final answer) can be placed in a result."""

    def boom(*args: object, **kwargs: object) -> object:
        raise AssertionError("replay touched an index or a tool for a refused viewer")

    monkeypatch.setattr(replay_module, "ToolRuntime", boom)
    monkeypatch.setattr(replay_module, "execute_tool_calls", boom)
    for recorded in ("engineer", "ops_manager", "compliance"):
        trace = recorded_as(recorded)
        with pytest.raises(ReplayNotAllowed) as caught:
            replay_run(trace, "support", fixture_index_dir)
        message = str(caught.value)
        assert trace.header.question not in message
        assert (trace.final_text or "") not in message


def test_refusal_does_not_need_an_index_folder(tmp_path: Path) -> None:
    with pytest.raises(ReplayNotAllowed):
        replay_run(recorded_as("compliance"), "support", tmp_path / "missing")


def test_a_trace_whose_role_was_edited_does_not_load(tmp_path: Path) -> None:
    # Changing the recorded role in the file (to make a run look viewable) breaks the hash.
    path = tmp_path / "t.json"
    text = committed_trace_path("fx-injection-stopped").read_text(encoding="utf-8")
    assert '"role": "engineer"' in text
    path.write_text(text.replace('"role": "engineer"', '"role": "support"', 1), encoding="utf-8")
    with pytest.raises(ValueError, match="edited"):
        load_trace(path)
