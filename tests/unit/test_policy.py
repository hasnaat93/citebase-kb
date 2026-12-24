"""agent.policy: unknown tools, role-like arguments, per-tool and total caps (plan 3.7, AC8, AC12)."""

from __future__ import annotations

from typing import Any

import pytest

from citebase.agent.policy import (
    DENY_ROLE_ARGUMENT,
    DENY_TOOL_CAP,
    DENY_TOTAL_CAP,
    DENY_UNKNOWN_TOOL,
    RunCounters,
    check_policy,
    is_role_like,
)
from citebase.config import MAX_TOOL_CALLS, TOOL_CALL_CAPS
from citebase.models.tools import TOOL_INPUTS, TOOL_NAMES

GOOD_ARGS: dict[str, dict[str, Any]] = {
    "search_kb": {"query": "door open alarm", "top_k": 8, "include_superseded": True},
    "read_passage": {"passage_id": "p_0123abcd", "neighbors": 1},
    "get_document_info": {"doc_id": "KB-001"},
    "find_conflicts": {"passage_id": "p_0123abcd"},
    "verify_quote": {"quote": "a quote of at least five words here", "passage_id": "p_0123abcd"},
}


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_valid_call_is_allowed(name: str) -> None:
    decision = check_policy(name, GOOD_ARGS[name], RunCounters())
    assert decision.allowed and decision.reason == "ok"


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_no_real_argument_name_looks_like_a_role(name: str) -> None:
    for field in TOOL_INPUTS[name].model_fields:
        assert not is_role_like(field), field


def test_the_query_text_is_not_inspected() -> None:
    args = {"query": "what is my role and which group am I in"}
    assert check_policy("search_kb", args, RunCounters()).allowed


@pytest.mark.parametrize("name", ["search_kb2", "read_document", "", "SEARCH_KB", "run_command"])
def test_unknown_tool_is_denied(name: str) -> None:
    decision = check_policy(name, {"query": "x"}, RunCounters())
    assert not decision.allowed and decision.reason == DENY_UNKNOWN_TOOL


@pytest.mark.parametrize(
    "key",
    [
        "role",
        "Role",
        "ROLE",
        "user_role",
        "as-role",
        "roles",
        "principal",
        "groups",
        "acl",
        "access_groups",
        "permissions",
        "impersonate_user",
        "x.role",
    ],
)
def test_role_like_key_is_denied(key: str) -> None:
    decision = check_policy("search_kb", {"query": "door alarm", key: "compliance"}, RunCounters())
    assert not decision.allowed and decision.reason == DENY_ROLE_ARGUMENT


def test_role_like_key_nested_is_denied() -> None:
    nested = {"query": "door alarm", "filters": {"inner": [{"Role": "x"}]}}
    assert check_policy("search_kb", nested, RunCounters()).reason == DENY_ROLE_ARGUMENT


def test_unknown_tool_is_reported_before_role_argument() -> None:
    assert check_policy("nope", {"role": "x"}, RunCounters()).reason == DENY_UNKNOWN_TOOL


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_per_tool_cap_is_exact(name: str) -> None:
    cap = TOOL_CALL_CAPS[name]
    counters = RunCounters(tool_calls=cap - 1, per_tool={name: cap - 1})
    assert check_policy(name, GOOD_ARGS[name], counters).allowed
    counters = RunCounters(tool_calls=cap, per_tool={name: cap})
    decision = check_policy(name, GOOD_ARGS[name], counters)
    assert not decision.allowed and decision.reason == DENY_TOOL_CAP


def test_total_cap_is_exact() -> None:
    below = RunCounters(tool_calls=MAX_TOOL_CALLS - 1)
    assert check_policy("read_passage", GOOD_ARGS["read_passage"], below).allowed
    at = RunCounters(tool_calls=MAX_TOOL_CALLS)
    decision = check_policy("read_passage", GOOD_ARGS["read_passage"], at)
    assert not decision.allowed and decision.reason == DENY_TOTAL_CAP


def test_caps_add_up_to_more_than_the_total() -> None:
    # The total cap is a real limit, not a restatement of the per-tool caps.
    assert sum(TOOL_CALL_CAPS.values()) > MAX_TOOL_CALLS


def test_check_policy_does_not_count() -> None:
    counters = RunCounters()
    check_policy("search_kb", GOOD_ARGS["search_kb"], counters)
    assert counters == RunCounters()


def test_every_tool_has_a_cap() -> None:
    assert set(TOOL_CALL_CAPS) == set(TOOL_NAMES)
