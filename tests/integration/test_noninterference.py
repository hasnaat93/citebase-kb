"""AC5: for each role, everything the role can observe equals what an index built WITHOUT the
role's forbidden documents gives, byte for byte (plan 3.2, 7).

Covered: the whole SearchResponse (hits, scores, ranks, flags, superseded_by, conflict flags,
explanations, the not-found text) in all three modes, with and without superseded documents and
with and without the evidence floor; the output of all five tools for every eval question and
every document and passage id of the corpus; and the six index files themselves (so counts and
statistics are the same too).

The comparison index is built from a copy of the generated corpus from which the files of the
role's forbidden documents were deleted. What counts as forbidden comes from the parsed control
blocks. The check functions live in leakage_helpers (shared with the mutation tests, AC7).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from citebase.config import ROLES, Role
from tests.integration.conftest import GeneratedCorpus
from tests.integration.leakage_helpers import (
    World,
    ac5_queries,
    check_files_equal,
    check_search_equal,
    check_tools_equal,
    eval_questions,
    make_world,
)


@pytest.fixture(scope="module")
def world(
    generated_corpus: GeneratedCorpus,
    built_indexes: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> World:
    return make_world(generated_corpus, built_indexes, tmp_path_factory)


@pytest.mark.parametrize("role", ROLES)
def test_the_comparison_index_really_lacks_the_forbidden_documents(
    role: Role, world: World
) -> None:
    forbidden = world.info.forbidden(role)
    assert forbidden, "a role with nothing forbidden proves nothing"
    assert set(world.rebuilt(role).docs) == world.info.visible(role)
    assert set(world.baseline(role).docs) == world.info.visible(role)
    assert not (forbidden & set(world.rebuilt(role).docs))
    assert len(eval_questions()) > 0


@pytest.mark.parametrize("role", ROLES)
def test_search_responses_equal_the_rebuilt_index(role: Role, world: World) -> None:
    result = check_search_equal(
        role, world.baseline(role), world.rebuilt(role), ac5_queries(world.info)
    )
    assert result.cases > 100
    assert result.ok, result.summary()


@pytest.mark.parametrize("role", ROLES)
def test_all_five_tools_equal_the_rebuilt_index(role: Role, world: World) -> None:
    result = check_tools_equal(
        role, world.baseline(role), world.rebuilt(role), world.info, ac5_queries(world.info)
    )
    assert result.cases > 1000
    assert result.ok, result.summary()


@pytest.mark.parametrize("role", ROLES)
def test_index_files_equal_the_rebuilt_index(role: Role, world: World, built_indexes: Path) -> None:
    # Counts, statistics, vectors, relations and the floor are all inside these files.
    result = check_files_equal(role, built_indexes, world.rebuilt_roots[role])
    assert result.ok, result.summary()
