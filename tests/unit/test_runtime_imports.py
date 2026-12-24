"""AC15 (runtime half): the hosted function never imports mcp, anthropic, pypdf, docx or reportlab.

A meta-path finder that refuses those names is installed in a child process before anything of
the project is imported; index.py and citebase.web.app are then imported and every endpoint is
used once (a lazy import inside a route would show up here too).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from citebase.config import ROLES
from citebase.index_store import write_role_index
from tests.fixtures_index import fixture_role_index, passage_id_of

REPO_ROOT = Path(__file__).resolve().parents[2]
BLOCKED = ("mcp", "anthropic", "pypdf", "docx", "reportlab")

CHILD = r"""
import asyncio, importlib.abc, importlib.util, json, sys
from pathlib import Path

BLOCKED = set(sys.argv[2].split(","))

class Blocker(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.partition(".")[0] in BLOCKED:
            raise ImportError("blocked by test: " + fullname)
        return None

assert not (BLOCKED & set(sys.modules)), "already imported before the blocker"
sys.meta_path.insert(0, Blocker())

control = {}
for name in sorted(BLOCKED):
    try:
        __import__(name)
        control[name] = "imported"
    except ImportError:
        control[name] = "blocked"

root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("entry_under_test", root / "index.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
import citebase.web.app as web_app  # noqa: E402
import httpx  # noqa: E402

pid = sys.argv[3]

async def main():
    transport = httpx.ASGITransport(app=web_app.create_app())
    codes = {}
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        calls = {
            "roles": c.get("/api/roles"),
            "health": c.get("/api/health"),
            "search": c.get("/api/search", params={"q": "door-open alarm minutes", "role": "support"}),
            "passage": c.get("/api/passage/" + pid, params={"role": "support"}),
            "doc": c.get("/api/doc/KB-001", params={"role": "support"}),
            "evals": c.get("/api/evals"),
            "verify": c.post("/api/verify", json={"role": "support",
                "quote": "After the alarm, call the driver and ask them to close the door."}),
        }
        for key, coro in calls.items():
            codes[key] = (await coro).status_code
    return codes

codes = asyncio.run(main())
loaded = sorted(n for n in BLOCKED if n in sys.modules or any(
    m.partition(".")[0] == n for m in sys.modules))
print(json.dumps({"control": control, "codes": codes, "loaded": loaded,
                  "entry_app": module.app is not None}))
"""


def test_entry_and_web_app_import_and_serve_without_the_five_packages(tmp_path: Path) -> None:
    index_dir = tmp_path / "index"
    for role in ROLES:
        write_role_index(fixture_role_index(role), index_dir / role)
    env = {
        k: v for k, v in os.environ.items() if k != "PYTHONPATH" and not k.startswith("CITEBASE_")
    }
    env["CITEBASE_INDEX_DIR"] = str(index_dir)
    work = tmp_path / "elsewhere"
    work.mkdir()
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            CHILD,
            str(REPO_ROOT),
            ",".join(BLOCKED),
            passage_id_of("KB-001", 0),
        ],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    out = json.loads(done.stdout.strip().splitlines()[-1])
    # Positive control: the blocker really refuses each of the five names.
    assert out["control"] == {name: "blocked" for name in BLOCKED}
    assert out["entry_app"] is True
    assert out["codes"] == {
        "roles": 200,
        "health": 200,
        "search": 200,
        "passage": 200,
        "doc": 200,
        "evals": 200,
        "verify": 200,
    }
    assert out["loaded"] == []
