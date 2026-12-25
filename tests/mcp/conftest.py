"""Fixtures for the MCP tests: role indexes built from tests/fixtures_index.py into a temp folder.

The fixture corpus is small and has the cases these tests need: a compliance-only document with
a canary word (KB-029), an HR-only one (KB-025), an engineering-only one (KB-009), a document with
a planted instruction (KB-031) and a conflicting pair (KB-001, KB-002).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from citebase.config import ROLES
from citebase.index_store import clear_index_cache, write_role_index
from tests.fixtures_index import fixture_role_index


@pytest.fixture(scope="session")
def mcp_index_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    clear_index_cache()
    root = tmp_path_factory.mktemp("mcp-index")
    for role in ROLES:
        write_role_index(fixture_role_index(role), root / role)
    return root
