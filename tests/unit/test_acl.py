"""ACL checks fail closed (plan 3.2)."""

from __future__ import annotations

import pytest

from citebase.config import ROLES
from citebase.models.docs import Chunk
from citebase.models.search import principal_for
from citebase.retrieval.acl import AccessError, assert_visible, is_visible


def chunk(acl: tuple[str, ...], pid: str = "p_00000001", doc: str = "KB-029") -> Chunk:
    return Chunk.model_validate(
        {
            "passage_id": pid,
            "doc_id": doc,
            "ordinal": 0,
            "text": "text",
            "char_start": 0,
            "char_end": 4,
            "acl": acl,
        }
    )


def test_visibility_follows_the_role_groups() -> None:
    support, engineer, ops, compliance = (principal_for(r) for r in ROLES)
    assert is_visible(support, ["public"]) and is_visible(support, ["support"])
    assert not is_visible(support, ["engineering"])
    assert is_visible(engineer, ["engineering"]) and not is_visible(engineer, ["hr"])
    assert is_visible(ops, ["hr"]) and is_visible(ops, ["ops"])
    assert not is_visible(ops, ["engineering"]) and not is_visible(ops, ["compliance"])
    assert is_visible(compliance, ["compliance"]) and not is_visible(compliance, ["hr"])
    # any shared group is enough
    assert is_visible(support, ["hr", "public"])


def test_an_empty_or_unknown_acl_is_visible_to_nobody() -> None:
    for role in ROLES:
        assert not is_visible(principal_for(role), [])
        assert not is_visible(principal_for(role), ["nonexistent"])


def test_assert_visible_passes_for_visible_chunks() -> None:
    assert_visible(principal_for("support"), [chunk(("public",)), chunk(("support",))])
    assert_visible(principal_for("compliance"), [])


def test_assert_visible_raises_and_names_nothing() -> None:
    bad = chunk(("compliance",), pid="p_0badc0de", doc="KB-029")
    with pytest.raises(AccessError) as info:
        assert_visible(principal_for("support"), [chunk(("public",)), bad])
    assert "KB-029" not in str(info.value) and "p_0badc0de" not in str(info.value)


def test_a_chunk_without_acl_fails_closed() -> None:
    with pytest.raises(AccessError):
        assert_visible(principal_for("compliance"), [chunk(())])


def test_access_error_is_not_a_plain_value_error() -> None:
    assert not issubclass(AccessError, ValueError)
