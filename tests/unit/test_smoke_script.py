"""scripts/smoke_deploy.sh against a stub HTTP server.

The script is what runs after a deploy. These tests start a tiny local server that answers like the
real API (or like a broken one) and check the exit status and the failure lines, so a check that
stops failing is noticed here and not on the hosted site.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "smoke_deploy.sh"
SH = shutil.which("sh")
CURL = shutil.which("curl")

pytestmark = pytest.mark.skipif(not (SH and CURL), reason="needs sh and curl")

ROLES = ["support", "engineer", "ops_manager", "compliance"]
NOT_FOUND = "Not found in the documents searched."


def _search(role: str, q: str, *, leak: bool) -> dict[str, object]:
    if q.startswith("xqzv"):
        return {"hits": [], "not_found": True, "note": NOT_FOUND}
    hits = [{"doc_id": "KB-001", "text": "door-open alarm"}]
    if role == "compliance" or leak:
        hits.append({"doc_id": "KB-029", "text": "restricted contract"})
    return {"hits": hits, "not_found": False, "note": ""}


def _handler(*, leak: bool, health_roles: list[str], html: bool) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:  # keep the test output quiet
            pass

        def _send(self, body: bytes, content_type: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            url = urlparse(self.path)
            if url.path == "/api/health":
                counts = {role: 5 for role in health_roles}
                health = {"roles_loaded": health_roles, "chunk_counts": counts}
                self._send(json.dumps(health, separators=(",", ":")).encode(), "application/json")
            elif url.path == "/api/search":
                query = parse_qs(url.query)
                found = _search(query["role"][0], query["q"][0], leak=leak)
                self._send(json.dumps(found, separators=(",", ":")).encode(), "application/json")
            elif url.path == "/":
                if html:
                    self._send(b"<!doctype html><html><body>x</body></html>", "text/html")
                else:
                    self._send(b'{"ok":true}', "application/json")
            else:
                self.send_error(404)

    return Handler


@contextmanager
def _server(
    *, leak: bool = False, health_roles: list[str] | None = None, html: bool = True
) -> Iterator[str]:
    roles = ROLES if health_roles is None else health_roles
    httpd = ThreadingHTTPServer(
        ("127.0.0.1", 0), _handler(leak=leak, health_roles=roles, html=html)
    )
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    assert SH
    return subprocess.run(
        [SH, str(SCRIPT), *args], capture_output=True, text=True, timeout=120, check=False
    )


def test_passes_against_a_correct_server() -> None:
    with _server() as base:
        result = _run(base)
    assert result.returncode == 0, result.stdout
    assert "all checks passed" in result.stdout
    assert "FAIL" not in result.stdout


def test_trailing_slash_in_the_base_url_is_accepted() -> None:
    with _server() as base:
        assert _run(base + "/").returncode == 0


def test_fails_when_support_search_leaks_the_restricted_document() -> None:
    with _server(leak=True) as base:
        result = _run(base)
    assert result.returncode == 1
    assert "FAIL  support search contains KB-029" in result.stdout


def test_fails_when_a_role_is_missing_from_health() -> None:
    with _server(health_roles=["support", "engineer", "ops_manager"]) as base:
        result = _run(base)
    assert result.returncode == 1
    assert "compliance(not loaded)" in result.stdout


def test_fails_when_the_root_is_not_html() -> None:
    with _server(html=False) as base:
        result = _run(base)
    assert result.returncode == 1
    assert "not HTML" in result.stdout


def test_fails_when_nothing_is_listening() -> None:
    with _server() as base:
        pass  # the server is stopped when the block ends, so the port is closed
    result = _run(base)
    assert result.returncode == 1
    assert "check(s) failed" in result.stdout


def test_usage_error_without_a_url() -> None:
    result = _run()
    assert result.returncode == 2
    assert "usage" in result.stderr
