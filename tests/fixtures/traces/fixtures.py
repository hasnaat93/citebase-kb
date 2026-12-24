"""pytest fixtures and builders shared by the agent tests (loop, tools, policy, replay, runs API).

Importing `fixture_index_dir` into a test module registers it there:
    from tests.fixtures.traces.fixtures import fixture_index_dir  # noqa: F401
"""

from __future__ import annotations

import shutil
from functools import cache
from pathlib import Path

import pytest

from citebase.agent.tools import ToolRuntime
from citebase.config import Role
from citebase.index_store import RoleIndex, clear_index_cache
from citebase.models.search import principal_for
from tests.fixtures.traces.make_traces import FIXTURE_FLOOR, HERE, write_fixture_indexes
from tests.fixtures_index import fixture_role_index

TRACE_NAMES = (
    "fx-answered",
    "fx-answered-generic",
    "fx-abstained-support",
    "fx-answer-rejected",
    "fx-injection-ignored",
    "fx-injection-stopped",
)


@cache
def pinned_index(role: Role) -> RoleIndex:
    """In-memory fixture index with the same pinned settings the fixture traces were built with."""
    return fixture_role_index(
        role, vector_method="ngram", default_mode="hybrid", floor=FIXTURE_FLOOR
    )


def runtime_for(role: Role) -> ToolRuntime:
    return ToolRuntime(principal_for(role), index=pinned_index(role))


@pytest.fixture(scope="session")
def fixture_index_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    clear_index_cache()
    return write_fixture_indexes(tmp_path_factory.mktemp("fixture-indexes"))


def committed_trace_path(name: str) -> Path:
    return HERE / f"{name}.json"


def copy_traces(dest: Path, names: tuple[str, ...] = TRACE_NAMES) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copyfile(committed_trace_path(name), dest / f"{name}.json")
    return dest
