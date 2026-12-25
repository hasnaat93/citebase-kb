"""AC6a and AC6b: a role cannot learn that a restricted document exists (plan 3.2, 7).

AC6a. A new random token on every run, and the canary of every document the role cannot see,
return exactly the constant floor-empty response, byte-equal to a nonsense query. Forbidden,
nonexistent and malformed ids give identical tool results. No index file of a role contains an
id, exact title, canary, file name or passage id of a document the role cannot see.

AC6b. Title and topic queries for restricted documents return exactly what the rebuilt index
returns, and no response (search, explanation or search_kb tool) contains an id, exact title,
canary or text of the restricted document. Public passages on nearby topics are expected.

Each check has a control that shows it can fail: canaries of visible documents ARE found, a
visible passage is not read as not_found, the byte scan finds a needle in an index that holds it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from citebase.config import ROLES, Role
from corpus.spec import canary_for
from tests.integration.conftest import GeneratedCorpus
from tests.integration.leakage_helpers import (
    World,
    check_byte_scan,
    check_canaries,
    check_id_uniformity,
    check_title_topic,
    fresh_token,
    make_world,
    needles_for,
    restricted_needles,
    scan_folder,
    title_topic_queries,
)


@pytest.fixture(scope="module")
def world(
    generated_corpus: GeneratedCorpus,
    built_indexes: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> World:
    return make_world(generated_corpus, built_indexes, tmp_path_factory)


# ------------------------------------------------------------------ AC6a
@pytest.mark.parametrize("role", ROLES)
def test_canaries_and_a_fresh_token_return_the_constant_empty_response(
    role: Role, world: World
) -> None:
    token = fresh_token(world.info)  # a new random token on every run
    result = check_canaries(role, world.baseline(role), world.info, token)
    assert result.cases > 10
    assert result.ok, result.summary()


def test_the_fresh_token_is_new_each_time_and_in_no_document(world: World) -> None:
    first, second = fresh_token(world.info), fresh_token(world.info)
    assert first != second
    text = "\n".join(c.text for c in world.info.chunks).lower()
    assert first not in text and second not in text


@pytest.mark.parametrize("role", ROLES)
def test_forbidden_nonexistent_and_malformed_ids_look_the_same(role: Role, world: World) -> None:
    result = check_id_uniformity(role, world.baseline(role), world.info)
    assert result.cases > 10
    assert result.ok, result.summary()


@pytest.mark.parametrize("role", ROLES)
def test_no_index_file_holds_anything_of_an_invisible_document(
    role: Role, world: World, built_indexes: Path
) -> None:
    result = check_byte_scan(role, built_indexes / role, world.info)
    assert result.ok, result.summary()


def test_the_byte_scan_can_find_things(world: World, built_indexes: Path) -> None:
    # Control: the compliance index holds the restricted documents it may see. Scanning it for
    # their identifiers must find them, in the JSON files and inside vec.npz.
    info = world.info
    visible_only_to_compliance = {
        d for d in info.visible("compliance") if d not in info.visible("support")
    }
    assert visible_only_to_compliance
    found = scan_folder(built_indexes / "compliance", needles_for(info, visible_only_to_compliance))
    docs_found = {line.split(": ", 1)[1].split(" ")[0] for line in found}
    assert visible_only_to_compliance <= docs_found, "the scan misses documents the index holds"
    assert any(line.startswith("vec.npz") for line in found), "the scan does not look in vec.npz"
    assert any(" canary" in line for line in found) and any(" title" in line for line in found)


def test_the_byte_scan_looks_at_every_file_of_the_folder(world: World, built_indexes: Path) -> None:
    names = {p.name for p in (built_indexes / "support").iterdir()}
    assert names == {
        "docs.json",
        "chunks.json",
        "bm25.json",
        "vec.npz",
        "relations.json",
        "meta.json",
    }


# ------------------------------------------------------------------ AC6b
@pytest.mark.parametrize("role", ROLES)
def test_title_and_topic_queries_for_restricted_documents(role: Role, world: World) -> None:
    result = check_title_topic(
        role, world.baseline(role), world.rebuilt(role), world.info, world.facts
    )
    assert result.cases > 10
    assert result.ok, result.summary()


@pytest.mark.parametrize("role", ROLES)
def test_the_title_and_topic_check_is_meaningful(role: Role, world: World) -> None:
    info = world.info
    needles = restricted_needles(role, info, world.facts)
    forbidden = info.forbidden(role)
    # Every restricted document keeps at least its canary and its title as a needle: no visible
    # text contains them (test_corpus asserts this for the generated corpus as well).
    for doc_id in forbidden:
        assert needles[f"{doc_id} canary"] == canary_for(doc_id)
        assert needles[f"{doc_id} title"] == info.title(doc_id)
    assert len(title_topic_queries(role, info, world.facts)) >= 3 * len(forbidden)
