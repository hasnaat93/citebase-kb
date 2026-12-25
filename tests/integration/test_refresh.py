"""AC21: document deletion and index refresh work (plan 6.2).

One copy of the generated corpus is changed twice and all four role indexes are rebuilt each time:

1. a document that only one role family can see is deleted;
2. a document every role can see is deleted, and three new documents are added, one with each of
   the access groups engineering, hr and public.

After each rebuild, for each role (leakage_helpers.check_state): deleted documents are gone from
the document list, the passages, the BM25 and vector tables, the relations, the tools and the
index bytes; passage ids of untouched documents are unchanged; an added document is present for
exactly the roles whose groups include its group, and for the others its token behaves like a
nonsense query and its id, title and token are not in their index files; a role that could not see
the deleted document gets an index folder identical to before.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from citebase.config import ROLES, Role
from tests.integration.conftest import GeneratedCorpus
from tests.integration.leakage_helpers import (
    RefreshStates,
    build_refresh_states,
    check_files_equal,
    check_state,
    load_info,
)


@pytest.fixture(scope="module")
def states(
    generated_corpus: GeneratedCorpus,
    built_indexes: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> RefreshStates:
    return build_refresh_states(
        load_info(generated_corpus.path), built_indexes, tmp_path_factory.mktemp("refresh")
    )


def test_the_changes_are_what_the_tests_assume(states: RefreshStates) -> None:
    info = states.info
    assert states.restricted_deleted in info.docs and states.visible_deleted in info.docs
    for role in ROLES:
        assert states.visible_deleted in info.visible(role)
    assert states.restricted_deleted not in info.visible("support")
    assert {n.acl for n in states.new_docs} == {"engineering", "hr", "public"}
    assert all(n.doc_id not in info.docs for n in states.new_docs)
    # who may see what, written out by hand (engineer: engineering; ops_manager: hr; all: public)
    seen = {n.acl: [r for r in ROLES if n.visible_to(r)] for n in states.new_docs}
    assert seen["engineering"] == ["engineer", "compliance"]
    assert seen["hr"] == ["ops_manager"]
    assert seen["public"] == list(ROLES)


@pytest.mark.parametrize("role", ROLES)
def test_deleting_a_restricted_document_removes_it_for_every_role_that_saw_it(
    role: Role, states: RefreshStates
) -> None:
    result = check_state(
        role,
        states.root_after_restricted_delete,
        states.baseline_root,
        states.info,
        deleted=[states.restricted_deleted],
        added=[],
    )
    assert result.cases > 5
    assert result.ok, result.summary()


def test_a_role_that_could_not_see_the_deleted_document_is_untouched(
    states: RefreshStates,
) -> None:
    unaffected = [r for r in ROLES if states.restricted_deleted not in states.info.visible(r)]
    assert unaffected and "compliance" not in unaffected
    for role in unaffected:
        result = check_files_equal(role, states.baseline_root, states.root_after_restricted_delete)
        assert result.cases >= 6 and result.ok, result.summary()
    # control: the role that did see it has a different folder
    assert not check_files_equal(
        "compliance", states.baseline_root, states.root_after_restricted_delete
    ).ok


def test_the_state_check_fails_when_the_claimed_change_did_not_happen(
    states: RefreshStates,
) -> None:
    root, base, info = states.root_after_restricted_delete, states.baseline_root, states.info
    # claim a deletion that was not made: the document is still in the index
    claimed = check_state("support", root, base, info, [states.visible_deleted], [])
    assert not claimed.ok
    # claim an addition that was not made
    added = check_state("engineer", root, base, info, [states.restricted_deleted], states.new_docs)
    assert not added.ok
    # the claim that matches reality passes
    assert check_state("support", root, base, info, [states.restricted_deleted], []).ok


@pytest.mark.parametrize("role", ROLES)
def test_deleting_a_document_every_role_sees_and_adding_three(
    role: Role, states: RefreshStates
) -> None:
    result = check_state(
        role,
        states.root_after_visible_delete_and_add,
        states.baseline_root,
        states.info,
        deleted=[states.restricted_deleted, states.visible_deleted],
        added=states.new_docs,
    )
    assert result.cases > 10
    assert result.ok, result.summary()
