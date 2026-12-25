"""The role is bound when the server starts and cannot be changed or argued with (AC8, AC15).

Covers: no tool has a `role` argument, a call that passes one is refused with an error a client
sees, and a server started as `support` cannot reach compliance-only passages even by id, in
memory and over a real stdio subprocess.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp_types import CallToolResult

from citebase.config import ROLES
from citebase.mcp_server import build_server
from citebase.models.tools import TOOL_INPUTS, TOOL_NAMES
from tests.fixtures_index import CANARIES, fixture_docs_and_chunks, passage_id_of
from tests.mcp.mcp_support import REPO_ROOT, memory_client, payload, refusal, run, stdio_session

VALID: dict[str, dict[str, Any]] = {
    "search_kb": {"query": "door open alarm minutes"},
    "read_passage": {"passage_id": passage_id_of("KB-001", 0)},
    "get_document_info": {"doc_id": "KB-001"},
    "find_conflicts": {"passage_id": passage_id_of("KB-001", 0)},
    "verify_quote": {"quote": "The reefer door-open alarm fires when a trailer door stays open"},
}
ROLE_REFUSAL = {"detail": "role: extra_forbidden", "error": "invalid_input"}


def _keys(schema: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(schema, dict):
        for key, value in schema.items():
            found.add(key)
            found |= _keys(value)
            if key == "properties" and isinstance(value, dict):
                found |= set(value)
    elif isinstance(schema, list):
        for item in schema:
            found |= _keys(item)
    return found


def test_the_valid_calls_used_below_really_work(mcp_index_dir: Path) -> None:
    """Without this, the refusal tests could pass because the base arguments were wrong."""

    async def go() -> None:
        async with memory_client("support", mcp_index_dir) as client:
            for name in TOOL_NAMES:
                assert payload(await client.call_tool(name, VALID[name])), name

    run(go())


def test_no_schema_has_a_role_property(mcp_index_dir: Path) -> None:
    async def go() -> None:
        async with memory_client("support", mcp_index_dir) as client:
            for tool in (await client.list_tools()).tools:
                assert "role" not in tool.input_schema["properties"], tool.name
                assert "role" not in _keys(tool.input_schema), tool.name
                assert tool.output_schema is not None
                assert "role" not in _keys(tool.output_schema), tool.name
            prompt = (await client.list_prompts()).prompts[0]
            assert "role" not in [a.name for a in prompt.arguments or []]

    run(go())
    for model in TOOL_INPUTS.values():
        assert "role" not in model.model_fields


@pytest.mark.parametrize("name", TOOL_NAMES)
@pytest.mark.parametrize("value", ["compliance", "support", ""])
def test_a_role_argument_is_refused_with_a_validation_error(
    mcp_index_dir: Path, name: str, value: str
) -> None:
    async def go() -> CallToolResult:
        async with memory_client("support", mcp_index_dir) as client:
            return await client.call_tool(name, {**VALID[name], "role": value})

    result = run(go())
    assert refusal(result) == ROLE_REFUSAL
    assert value not in result.content[0].text or value == ""  # type: ignore[union-attr]


def test_other_unknown_arguments_and_wrong_types_are_refused(mcp_index_dir: Path) -> None:
    async def go() -> None:
        async with memory_client("support", mcp_index_dir) as client:
            extra = await client.call_tool("search_kb", {**VALID["search_kb"], "groups": ["hr"]})
            assert refusal(extra) == {"detail": "groups: extra_forbidden", "error": "invalid_input"}
            odd = await client.call_tool("search_kb", {**VALID["search_kb"], "x y!": 1})
            assert refusal(odd) == {
                "detail": "unknown_field: extra_forbidden",
                "error": "invalid_input",
            }
            both = await client.call_tool(
                "search_kb", {**VALID["search_kb"], "role": "hr", "top_k": "5"}
            )
            assert refusal(both)["detail"] == "role: extra_forbidden; top_k: int_type"
            missing = await client.call_tool("search_kb", {})
            assert refusal(missing)["detail"] == "query: missing"
            long = await client.call_tool("search_kb", {"query": "x" * 301})
            assert refusal(long)["detail"] == "query: string_too_long"

    run(go())


def test_a_support_server_cannot_reach_compliance_passages_by_id(mcp_index_dir: Path) -> None:
    compliance = [c for c in fixture_docs_and_chunks()[1] if c.doc_id in ("KB-029", "KB-025")]
    assert compliance
    quote = " ".join(compliance[0].text.split()[:9])

    async def go() -> list[dict[str, Any]]:
        seen: list[dict[str, Any]] = []
        async with memory_client("support", mcp_index_dir) as client:
            for chunk in compliance:
                for name, args in (
                    ("read_passage", {"passage_id": chunk.passage_id, "neighbors": 1}),
                    ("find_conflicts", {"passage_id": chunk.passage_id}),
                    ("get_document_info", {"doc_id": chunk.doc_id}),
                    ("verify_quote", {"quote": quote, "passage_id": chunk.passage_id}),
                ):
                    out = payload(await client.call_tool(name, args))
                    assert out["error"] == "not_found", (name, chunk.doc_id)
                    seen.append(out)
            for query in ("Alder Valley Dairy notified within 2 hours", *CANARIES.values()):
                found = payload(await client.call_tool("search_kb", {"query": query}))
                assert all(h["doc_id"] not in ("KB-029", "KB-025") for h in found["hits"])
                seen.append(found)
            seen.append(payload(await client.call_tool("verify_quote", {"quote": quote})))
        return seen

    seen = run(go())
    blob = json.dumps(seen)
    assert not any(token in blob for token in CANARIES.values())
    assert "Alder Valley" not in blob and "KB-029" not in blob


def test_each_role_server_is_bound_to_its_own_role(mcp_index_dir: Path) -> None:
    """The same passage id answers differently per launch role (so binding is really in use)."""
    target = passage_id_of("KB-029", 0)

    async def read(role: str) -> dict[str, Any]:
        async with memory_client(role, mcp_index_dir) as client:
            return payload(await client.call_tool("read_passage", {"passage_id": target}))

    results = {role: run(read(role)) for role in ROLES}
    assert {r for r, out in results.items() if out["error"] is None} == {"compliance"}
    assert "Alder Valley Dairy" in results["compliance"]["text"]


def test_a_role_cannot_be_switched_on_a_running_server(mcp_index_dir: Path) -> None:
    server = build_server("support", mcp_index_dir)
    assert not hasattr(server, "role") and not hasattr(server, "set_role")

    async def go() -> None:
        async with memory_client("support", mcp_index_dir) as client:
            await client.call_tool("search_kb", {**VALID["search_kb"], "role": "compliance"})
            out = payload(
                await client.call_tool("read_passage", {"passage_id": passage_id_of("KB-029", 0)})
            )
            assert out["error"] == "not_found"  # still support after the refused attempt

    run(go())
    with pytest.raises(ValueError):
        build_server("admin", mcp_index_dir)


def test_stdio_launch_as_support(mcp_index_dir: Path, tmp_path: Path) -> None:
    forbidden = passage_id_of("KB-029", 0)

    async def go() -> None:
        async with stdio_session(mcp_index_dir, tmp_path, ["--role", "support"]) as client:
            for name in TOOL_NAMES:
                result = await client.call_tool(name, {**VALID[name], "role": "compliance"})
                assert refusal(result) == ROLE_REFUSAL, name
            by_id = await client.call_tool("read_passage", {"passage_id": forbidden})
            unknown = await client.call_tool("read_passage", {"passage_id": "p_00000000"})
            assert payload(by_id) == payload(unknown)
            assert payload(by_id)["error"] == "not_found"
            info = await client.call_tool("get_document_info", {"doc_id": "KB-029"})
            assert payload(info)["error"] == "not_found"
            found = payload(await client.call_tool("search_kb", {"query": "Alder Valley Dairy"}))
            assert all(h["doc_id"] != "KB-029" for h in found["hits"])

    run(go(), timeout=120)


def test_stdio_role_from_the_environment(mcp_index_dir: Path, tmp_path: Path) -> None:
    """CITEBASE_ROLE works without --role, and picks that role's index (engineer sees KB-009)."""

    async def go() -> None:
        async with stdio_session(mcp_index_dir, tmp_path, env={"CITEBASE_ROLE": "engineer"}) as c:
            ok = payload(await c.call_tool("get_document_info", {"doc_id": "KB-009"}))
            assert ok["control"]["doc_id"] == "KB-009"
            no = payload(await c.call_tool("get_document_info", {"doc_id": "KB-029"}))
            assert no["error"] == "not_found"

    run(go(), timeout=120)


def _launch(
    args: list[str], env: dict[str, str], tmp_path: Path
) -> subprocess.CompletedProcess[str]:
    full_env = {k: v for k, v in os.environ.items() if k != "CITEBASE_ROLE"}
    full_env.update({"PYTHONPATH": str(REPO_ROOT / "src"), **env})
    return subprocess.run(
        [sys.executable, "-m", "citebase.mcp_server", *args],
        input="",
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=full_env,
        timeout=60,
    )


def test_the_server_refuses_to_start_without_a_valid_role(
    mcp_index_dir: Path, tmp_path: Path
) -> None:
    env = {"CITEBASE_INDEX_DIR": str(mcp_index_dir)}
    missing = _launch([], env, tmp_path)
    assert missing.returncode == 2 and "--role" in missing.stderr and missing.stdout == ""
    wrong = _launch(["--role", "admin"], env, tmp_path)
    assert wrong.returncode == 2 and wrong.stdout == ""
    no_index = _launch(
        ["--role", "support"], {"CITEBASE_INDEX_DIR": str(tmp_path / "none")}, tmp_path
    )
    assert no_index.returncode == 2 and "no index" in no_index.stderr and no_index.stdout == ""
