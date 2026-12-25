"""Start two local API servers, run tests/browser/smoke.mjs against them, stop both (AC20).

    python tests/browser/run_smoke.py [screenshot folder]
    CITEBASE_README_SHOT=docs/screenshot.png python tests/browser/run_smoke.py ...   (also writes the README image)

* the first server uses the committed role indexes (data/index) and the committed eval results
  (evals/results), with an empty trace folder, so the Search, Document, Quote and Evals screens
  are checked against real data;
* the second uses fixture indexes and fixture traces (tests/fixtures/traces), so the Runs screen
  is checked against runs that match, diverge and are not viewable.

Both servers are threads of this process: nothing is left running. Needs Node, Chrome and
`npm ci` (playwright-core only; no browser is downloaded).
"""

from __future__ import annotations

import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

import uvicorn  # noqa: E402

from citebase.config import INDEX_DIR  # noqa: E402
from citebase.web.app import create_app  # noqa: E402
from tests.fixtures.traces.fixtures import copy_traces  # noqa: E402
from tests.fixtures.traces.make_traces import write_fixture_indexes  # noqa: E402


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start(app: object) -> tuple[uvicorn.Server, threading.Thread, int]:
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")  # type: ignore[arg-type]
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            return server, thread, port
        time.sleep(0.1)
    raise RuntimeError("server did not start")


def main() -> int:
    node = shutil.which("node")
    if node is None or not (ROOT / "node_modules" / "playwright-core").is_dir():
        print("needs node and `npm ci` (playwright-core) in the repo root", file=sys.stderr)
        return 2
    shots = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(tempfile.mkdtemp("-shots"))
    tmp = Path(tempfile.mkdtemp(prefix="citebase-smoke-"))
    try:
        empty_traces = tmp / "no-traces"
        empty_traces.mkdir()
        fixture_index = write_fixture_indexes(tmp / "fixture-index")
        fixture_traces = copy_traces(tmp / "fixture-traces")
        static = ROOT / "public"
        real = create_app(
            INDEX_DIR, empty_traces, results_dir=ROOT / "evals" / "results", static_dir=static
        )
        fixture = create_app(
            fixture_index, fixture_traces, results_dir=ROOT / "evals" / "results", static_dir=static
        )
        first, first_thread, first_port = _start(real)
        second, second_thread, second_port = _start(fixture)
        try:
            code = subprocess.run(
                [
                    node,
                    str(ROOT / "tests" / "browser" / "smoke.mjs"),
                    f"http://127.0.0.1:{first_port}",
                    f"http://127.0.0.1:{second_port}",
                    str(shots),
                ],
                cwd=str(ROOT),
                check=False,
            ).returncode
        finally:
            first.should_exit = True
            second.should_exit = True
            first_thread.join(10)
            second_thread.join(10)
        print(f"screenshots: {shots}")
        return code
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
