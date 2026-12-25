"""AC7: the leakage checks can fail (plan 3.2, 7; course 2, diligence).

A leakage test that cannot fail proves nothing, so each check family from AC5, AC6a and AC6b is
run, through the very same functions (leakage_helpers.run_checks_on), against designs that DO
leak, and must report violations:

(a) retrieval pointed at an index over all documents, and the same index with the ACL checks
    taken out (the assertion in search() and the visibility test in the tools);
(b) one global index with the role's ACL applied to the results afterwards. This passes a
    naive "no forbidden hit" check; only the differential (the role's own index, built without
    the forbidden documents) sees that scores and ranks moved, because the global index's IDF
    and vector basis include text the role may not read.

Every mutated variant is asserted to really differ from the real one (more documents and passages)
so a mutation that quietly did nothing cannot pass.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from citebase.config import ROLES, Role
from tests.integration.conftest import GeneratedCorpus
from tests.integration.leakage_helpers import (
    CHECK_FAMILIES,
    MUTANTS,
    World,
    ac5_queries,
    access_error_on_unpatched,
    compare_with_global,
    make_world,
    mutant_index,
    own_hits,
    run_mutant,
)


@pytest.fixture(scope="module")
def world(
    generated_corpus: GeneratedCorpus,
    built_indexes: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> World:
    return make_world(generated_corpus, built_indexes, tmp_path_factory)


@pytest.mark.parametrize("mutant", MUTANTS)
@pytest.mark.parametrize("role", ROLES)
def test_mutated_variant_really_differs_from_the_real_index(
    role: Role, mutant: str, world: World
) -> None:
    index = mutant_index(world, role, mutant)
    rebuilt = world.rebuilt(role)
    assert index.role == role
    assert set(index.docs) > set(rebuilt.docs)
    assert len(index.chunks) > len(rebuilt.chunks)
    forbidden_chunks = {c.passage_id for c in index.chunks} - {c.passage_id for c in rebuilt.chunks}
    assert forbidden_chunks
    assert index.meta.n_docs > rebuilt.meta.n_docs  # even the counts differ


@pytest.mark.parametrize("mutant", MUTANTS)
@pytest.mark.parametrize("role", ROLES)
def test_every_check_family_fails_on_a_mutated_variant(
    role: Role, mutant: str, world: World, tmp_path: Path
) -> None:
    results = run_mutant(world, role, mutant, tmp_path)
    assert set(results) == set(CHECK_FAMILIES)
    for family in CHECK_FAMILIES:
        assert results[family].violations, (
            f"{family} still passes against the '{mutant}' variant for {role}: "
            "the check cannot detect this leak"
        )


@pytest.mark.parametrize("role", ROLES)
def test_with_the_acl_checks_in_place_an_all_documents_index_fails_closed(
    role: Role, world: World
) -> None:
    result = access_error_on_unpatched(world, role)
    assert result.ok, result.summary()


@pytest.mark.parametrize("role", ROLES)
def test_a_global_index_with_post_hoc_filtering_shows_a_score_or_rank_difference(
    role: Role, world: World
) -> None:
    queries = ac5_queries(world.info)
    global_index = world.all_docs(role, restore_acl=True)
    assert len(global_index.chunks) > len(world.rebuilt(role).chunks)

    # the differential has a floor of its own: the shipped index and the rebuilt one never differ
    for query in queries:
        assert own_hits(world.baseline(role), role, query, "bm25", 5) == own_hits(
            world.rebuilt(role), role, query, "bm25", 5
        )

    bm25 = compare_with_global(world, role, "bm25", queries)
    vector = compare_with_global(world, role, "vector", queries)
    hybrid = compare_with_global(world, role, "hybrid", queries)
    # a naive test (is any returned passage forbidden?) is satisfied by the global design
    assert bm25.invisible_hits == vector.invisible_hits == hybrid.invisible_hits == 0
    # the differential is not: the same passage has another score or rank for at least one query
    assert bm25.queries_with_shared_difference >= 1, bm25
    assert vector.queries_with_shared_difference >= 1, vector
    assert bm25.queries_compared == len(queries) > 0
    # (hybrid is an RRF of ranks; it may or may not move, so it is reported, not required)
    assert hybrid.queries_with_list_difference >= 0
