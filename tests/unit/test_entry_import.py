"""AC23: the hosted bundle imports and answers from any working directory.

The package is not installed in the venv (pyproject: package = false), so a child process started
in an empty temp directory with no PYTHONPATH can only find `citebase` if index.py puts
<root>/src on sys.path itself. That is the Vercel situation.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from citebase.config import ROLES
from citebase.index_store import write_role_index
from tests.fixtures_index import fixture_role_index

REPO_ROOT = Path(__file__).resolve().parents[2]

CHILD = r"""
import asyncio, importlib.util, json, os, sys
from pathlib import Path

root = Path(sys.argv[1])
assert importlib.util.find_spec("citebase") is None, "citebase is importable before index.py runs"
for entry in sys.path:
    assert Path(entry or ".").resolve() != (root / "src").resolve(), "src is already on sys.path"

spec = importlib.util.spec_from_file_location("entry_under_test", root / "index.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

import citebase
assert Path(citebase.__file__).resolve().is_relative_to(root / "src"), citebase.__file__

import httpx

async def main():
    transport = httpx.ASGITransport(app=module.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        health = await client.get("/api/health")
        roles = await client.get("/api/roles")
    print(json.dumps({
        "status": health.status_code, "health": health.json(), "roles": roles.status_code,
        "cwd": os.getcwd(), "has_app": hasattr(module, "app"),
    }))

asyncio.run(main())
"""


def _child_env(**extra: str) -> dict[str, str]:
    env = {
        k: v for k, v in os.environ.items() if k != "PYTHONPATH" and not k.startswith("CITEBASE_")
    }
    env.update(extra)
    return env


def _run(cwd: Path, env: dict[str, str]) -> dict[str, object]:
    done = subprocess.run(
        [sys.executable, "-c", CHILD, str(REPO_ROOT)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_index_py_serves_health_from_an_empty_directory_without_src_on_the_path(
    tmp_path: Path,
) -> None:
    index_dir = tmp_path / "index"
    for role in ROLES:
        write_role_index(fixture_role_index(role), index_dir / role)
    work = tmp_path / "elsewhere"
    work.mkdir()
    out = _run(work, _child_env(CITEBASE_INDEX_DIR=str(index_dir)))
    assert out["status"] == 200 and out["roles"] == 200 and out["has_app"]
    health = out["health"]
    assert isinstance(health, dict) and health["ok"] is True
    assert health["roles_loaded"] == list(ROLES)
    assert all(n > 0 for n in health["chunk_counts"].values())
    assert Path(str(out["cwd"])).resolve() == work.resolve()


def test_index_py_finds_the_committed_index_by_its_own_location(tmp_path: Path) -> None:
    """No environment override: the default index folder comes from the package location."""
    if not (REPO_ROOT / "data" / "index" / "support" / "meta.json").exists():
        pytest.skip("data/index has not been built yet")
    work = tmp_path / "elsewhere"
    work.mkdir()
    out = _run(work, _child_env())
    assert out["status"] == 200
    health = out["health"]
    assert isinstance(health, dict) and health["ok"] is True
    assert sorted(health["roles_loaded"]) == sorted(ROLES)


def test_the_child_really_cannot_import_citebase_without_index_py(tmp_path: Path) -> None:
    """Control: the same interpreter, directory and environment cannot import the package."""
    done = subprocess.run(
        [sys.executable, "-c", "import citebase"],
        cwd=tmp_path,
        env=_child_env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode != 0 and "ModuleNotFoundError" in done.stderr
