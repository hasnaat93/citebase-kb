"""`.mcp.json` is what Claude Code reads. It must stay relative, personal-path free and working."""

from __future__ import annotations

import json
import os
import shutil

import pytest
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

from citebase.config import INDEX_DIR
from tests.mcp.mcp_support import REPO_ROOT, payload, run

CONFIG = REPO_ROOT / ".mcp.json"


def _entry() -> dict[str, object]:
    data = json.loads(CONFIG.read_text(encoding="utf-8"))
    assert list(data) == ["mcpServers"] and list(data["mcpServers"]) == ["citebase"]
    entry: dict[str, object] = data["mcpServers"]["citebase"]
    return entry


def test_the_config_is_a_relative_stdio_launch_as_support() -> None:
    entry = _entry()
    assert entry["type"] == "stdio" and entry["command"] == "uv"
    args = entry["args"]
    assert isinstance(args, list)
    assert args == [
        "run",
        "--extra",
        "dev",
        "python",
        "-m",
        "citebase.mcp_server",
        "--role",
        "support",
    ]
    assert entry["env"] == {"PYTHONPATH": "src"}
    text = CONFIG.read_text(encoding="utf-8")
    assert ":\\" not in text and ":/" not in text and "/Users/" not in text and "~" not in text


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not installed")
@pytest.mark.skipif(not (INDEX_DIR / "support" / "meta.json").exists(), reason="no built index")
def test_the_command_in_the_config_starts_a_working_support_server() -> None:
    entry = _entry()
    params = StdioServerParameters(
        command=str(entry["command"]),
        args=[str(a) for a in entry["args"]],  # type: ignore[attr-defined]
        env={str(k): str(v) for k, v in entry["env"].items()},  # type: ignore[attr-defined]
        cwd=REPO_ROOT,  # Claude Code starts project servers in the project folder
    )

    async def go() -> None:
        with open(os.devnull, "w") as errlog:
            async with Client(stdio_client(params, errlog=errlog)) as client:
                tools = (await client.list_tools()).tools
                assert len(tools) == 5
                found = payload(
                    await client.call_tool("search_kb", {"query": "door open alarm minutes"})
                )
                assert found["hits"]
                hits = payload(
                    await client.call_tool("search_kb", {"query": "Alder Valley Dairy contract"})
                )["hits"]
                assert all(h["doc_id"] != "KB-029" for h in hits)

    run(go(), timeout=120)
