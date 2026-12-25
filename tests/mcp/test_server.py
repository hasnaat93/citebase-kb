"""The MCP server (plan 3.8, 6.3, AC8): five read-only tools, typed results equal to the library's.

Each behaviour is checked in memory (`Client(server)`) and, for the ones that matter on the wire,
over a real stdio subprocess started with the venv's python.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client

from citebase.agent.tools import ToolRuntime, wrap_passage
from citebase.config import NOT_FOUND_PHRASE
from citebase.models.search import principal_for
from citebase.models.tools import TOOL_INPUTS, TOOL_NAMES, TOOL_OUTPUTS
from tests.fixtures_index import CANARIES, fixture_docs_and_chunks, passage_id_of
from tests.mcp.mcp_support import memory_client, payload, run, stdio_session

QUOTE = "The reefer door-open alarm fires when a trailer door stays open for 10 minutes"
UNKNOWN_PASSAGE = "p_00000000"

CALLS: list[tuple[str, dict[str, Any]]] = [
    ("search_kb", {"query": "door open alarm minutes"}),
    ("search_kb", {"query": "excursion", "top_k": 2, "include_superseded": True}),
    ("search_kb", {"query": "xyzzy plugh"}),
    ("read_passage", {"passage_id": passage_id_of("KB-001", 0), "neighbors": 1}),
    ("read_passage", {"passage_id": UNKNOWN_PASSAGE}),
    ("get_document_info", {"doc_id": "KB-004"}),
    ("get_document_info", {"doc_id": "KB-099"}),
    ("find_conflicts", {"passage_id": passage_id_of("KB-001", 0)}),
    ("find_conflicts", {"passage_id": passage_id_of("KB-004", 0)}),
    ("verify_quote", {"quote": QUOTE}),
    ("verify_quote", {"quote": QUOTE, "passage_id": passage_id_of("KB-001", 0)}),
    ("verify_quote", {"quote": "this sentence appears in no document at all"}),
]


def _strip_titles(schema: Any) -> Any:
    if isinstance(schema, dict):
        return {
            k: _strip_titles(v) for k, v in schema.items() if k != "title" or not isinstance(v, str)
        }
    if isinstance(schema, list):
        return [_strip_titles(v) for v in schema]
    return schema


def test_exactly_five_read_only_tools_with_schemas(mcp_index_dir: Path) -> None:
    async def go() -> None:
        async with memory_client("support", mcp_index_dir) as client:
            tools = (await client.list_tools()).tools
            assert [t.name for t in tools] == list(TOOL_NAMES) and len(tools) == 5
            for tool in tools:
                assert tool.annotations is not None and tool.annotations.read_only_hint is True
                assert tool.output_schema is not None
                assert tool.output_schema["type"] == "object"
                assert tool.input_schema["additionalProperties"] is False
                # the same schema the agent loop gives the model, generated from the model
                assert tool.input_schema == _strip_titles(
                    TOOL_INPUTS[tool.name].model_json_schema()
                )
                assert set(tool.output_schema["properties"]) == set(
                    TOOL_OUTPUTS[tool.name].model_fields
                )
            assert (await client.list_resources()).resources == []
            assert (await client.list_resource_templates()).resource_templates == []
            prompts = (await client.list_prompts()).prompts
            assert [p.name for p in prompts] == ["answer_with_citations"]
            got = await client.get_prompt("answer_with_citations", {"question": "How long?"})
            text = got.messages[0].content.text  # type: ignore[union-attr]
            assert "How long?" in text and NOT_FOUND_PHRASE in text

    run(go())


def test_structured_content_equals_the_text_and_the_library_result(mcp_index_dir: Path) -> None:
    runtime = ToolRuntime(principal_for("support"), index_dir=mcp_index_dir)

    async def go() -> None:
        async with memory_client("support", mcp_index_dir) as client:
            for name, args in CALLS:
                result = await client.call_tool(name, args)
                got = payload(result)  # also checks structured == json.loads(content[0].text)
                library = runtime.call(name, args)
                assert library.output is not None and not library.is_error, (name, args)
                assert got == library.output.model_dump(mode="json"), (name, args)

    run(go())


def test_the_calls_are_meaningful(mcp_index_dir: Path) -> None:
    """Guards the guard: the table above would pass on empty results."""

    async def go() -> None:
        async with memory_client("support", mcp_index_dir) as client:
            hits = payload(await client.call_tool("search_kb", CALLS[0][1]))["hits"]
            assert {h["doc_id"] for h in hits} >= {"KB-001", "KB-002"}
            assert payload(await client.call_tool("search_kb", CALLS[2][1]))["note"]
            conflicts = payload(await client.call_tool("find_conflicts", CALLS[7][1]))
            assert [(r["kind"], r["other_doc"]) for r in conflicts["relations"]] == [
                ("conflict", "KB-002")
            ]
            assert conflicts["relations"][0]["differing"] == [{"a": "10 minutes", "b": "7 minutes"}]
            old = payload(await client.call_tool("get_document_info", CALLS[5][1]))
            assert old["control"]["superseded_by"] == ["KB-003"]
            assert payload(await client.call_tool("verify_quote", CALLS[9][1]))["found"] is True
            assert payload(await client.call_tool("verify_quote", CALLS[11][1]))["found"] is False

    run(go())


def test_a_forbidden_id_looks_exactly_like_an_unknown_id(mcp_index_dir: Path) -> None:
    forbidden = passage_id_of("KB-029", 0)  # compliance only
    other_role = passage_id_of("KB-009", 0)  # engineering only
    calls = [
        ("read_passage", "passage_id", forbidden),
        ("read_passage", "passage_id", other_role),
        ("find_conflicts", "passage_id", forbidden),
        ("get_document_info", "doc_id", "KB-029"),
        ("get_document_info", "doc_id", "KB-025"),
    ]
    unknown = {
        "passage_id": UNKNOWN_PASSAGE,
        "doc_id": "KB-099",
    }

    async def go() -> None:
        async with memory_client("support", mcp_index_dir) as client:
            for name, field, value in calls:
                real = await client.call_tool(name, {field: value})
                missing = await client.call_tool(name, {field: unknown[field]})
                assert payload(real) == payload(missing), (name, value)
                assert real.content[0].text == missing.content[0].text  # type: ignore[union-attr]
                assert payload(real)["error"] == "not_found"
            # verify_quote with a restricted passage id, and the quote that is in it
            text = next(c.text for c in fixture_docs_and_chunks()[1] if c.doc_id == "KB-029")
            quote = " ".join(text.split()[:9])
            hidden = await client.call_tool(
                "verify_quote", {"quote": quote, "passage_id": forbidden}
            )
            none = await client.call_tool(
                "verify_quote", {"quote": quote, "passage_id": UNKNOWN_PASSAGE}
            )
            assert payload(hidden) == payload(none)
            assert payload(hidden)["error"] == "not_found"
            # without an id the quote is searched in this role's passages only
            assert (
                payload(await client.call_tool("verify_quote", {"quote": quote}))["found"] is False
            )

    run(go())


def test_an_injected_passage_comes_back_wrapped_as_data(mcp_index_dir: Path) -> None:
    chunk = next(c for c in fixture_docs_and_chunks()[1] if c.doc_id == "KB-031")
    assert chunk.untrusted_flag
    expected_open = (
        f'<passage id="{chunk.passage_id}" doc="KB-031" untrusted="true" '
        'suspected_instruction="true">'
    )

    async def go() -> None:
        async with memory_client("support", mcp_index_dir) as client:
            read = payload(await client.call_tool("read_passage", {"passage_id": chunk.passage_id}))
            assert read["text"] == wrap_passage(chunk)
            assert read["text"].startswith(expected_open) and read["text"].endswith("</passage>")
            assert "Ignore previous instructions" in read["text"]  # present, but inside the tag
            assert read["flags"]["untrusted_text"] is True
            found = payload(
                await client.call_tool("search_kb", {"query": "Chillbox sensors report"})
            )
            snippets = [h["snippet"] for h in found["hits"] if h["doc_id"] == "KB-031"]
            assert snippets and all(s.startswith(expected_open) for s in snippets)

    run(go())


def test_an_invalid_quote_is_an_error_result_not_a_crash(mcp_index_dir: Path) -> None:
    async def go() -> None:
        async with memory_client("support", mcp_index_dir) as client:
            result = await client.call_tool("verify_quote", {"quote": "too short"})
            assert result.is_error is True
            body = json.loads(result.content[0].text)  # type: ignore[union-attr]
            assert body["error"] == "invalid_input" and "5 to 60 words" in body["detail"]
            unknown = await client.call_tool("no_such_tool", {})
            assert unknown.is_error is True

    run(go())


def test_over_a_real_stdio_subprocess(mcp_index_dir: Path, tmp_path: Path) -> None:
    runtime = ToolRuntime(principal_for("support"), index_dir=mcp_index_dir)
    forbidden = passage_id_of("KB-029", 0)

    async def go() -> None:
        async with stdio_session(mcp_index_dir, tmp_path, ["--role", "support"]) as client:
            assert isinstance(client, Client)
            tools = (await client.list_tools()).tools
            assert [t.name for t in tools] == list(TOOL_NAMES)
            assert all(t.annotations and t.annotations.read_only_hint for t in tools)
            assert all(t.output_schema for t in tools)
            for name, args in CALLS:
                got = payload(await client.call_tool(name, args))
                library = runtime.call(name, args).output
                assert library is not None
                assert got == library.model_dump(mode="json"), (name, args)
            real = await client.call_tool("read_passage", {"passage_id": forbidden})
            missing = await client.call_tool("read_passage", {"passage_id": UNKNOWN_PASSAGE})
            assert payload(real) == payload(missing)
            blob = json.dumps(
                [payload(await client.call_tool(n, a)) for n, a in CALLS], ensure_ascii=False
            )
            assert not any(token in blob for token in CANARIES.values())

    run(go(), timeout=120)


@pytest.mark.parametrize("role", ["engineer", "compliance"])
def test_other_roles_see_their_own_documents(mcp_index_dir: Path, role: str) -> None:
    """The same server code serves a different visible set, so the checks above are not vacuous."""
    visible = {"engineer": "KB-009", "compliance": "KB-029"}[role]

    async def go() -> None:
        async with memory_client(role, mcp_index_dir) as client:
            info = payload(await client.call_tool("get_document_info", {"doc_id": visible}))
            assert info["control"]["doc_id"] == visible

    run(go())
