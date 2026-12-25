"""Helpers shared by the MCP tests (no test collection here)."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import AsyncIterator, Awaitable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp_types import CallToolResult

from citebase.mcp_server import build_server

REPO_ROOT = Path(__file__).resolve().parents[2]


def run[T](coro: Awaitable[T], timeout: float = 90.0) -> T:
    """Run one coroutine to completion (no pytest-asyncio), with a hard time limit."""

    async def guarded() -> T:
        with anyio.fail_after(timeout):
            return await coro

    return anyio.run(guarded)


@asynccontextmanager
async def memory_client(role: str, index_dir: Path) -> AsyncIterator[Client]:
    async with Client(build_server(role, index_dir)) as client:
        yield client


@asynccontextmanager
async def stdio_session(
    index_dir: Path,
    cwd: Path,
    args: list[str] | None = None,
    env: dict[str, str] | None = None,
) -> AsyncIterator[Client]:
    """A real subprocess: the venv's own python, PYTHONPATH=src, cwd outside the repo, so the
    test does not depend on installation or on the working directory."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "citebase.mcp_server", *(args or [])],
        env={
            "PYTHONPATH": str(REPO_ROOT / "src"),
            "CITEBASE_INDEX_DIR": str(index_dir),
            **(env or {}),
        },
        cwd=cwd,
    )
    with open(os.devnull, "w") as errlog:
        async with Client(stdio_client(params, errlog=errlog)) as client:
            yield client


def payload(result: CallToolResult) -> dict[str, Any]:
    """structured_content, after checking it equals the JSON text of the first content block."""
    assert result.is_error is False
    assert result.structured_content is not None
    assert json.loads(result.content[0].text) == result.structured_content  # type: ignore[union-attr]
    return result.structured_content


def refusal(result: CallToolResult) -> dict[str, Any]:
    """The JSON error text of an is_error result, which has no structured content."""
    assert result.is_error is True
    assert result.structured_content is None
    assert len(result.content) == 1
    return json.loads(result.content[0].text)  # type: ignore[union-attr]
