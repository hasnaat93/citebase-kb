"""AC23 (size half): what the hosted function would include, and the security headers.

`scripts/check_bundle.py` applies the exclude globs of `vercel.json` to the repository files,
sums the sizes and checks the expected folders. These tests run it on the real repository and on
small throwaway trees, so a wrong glob, a missing folder or an oversized bundle is reported.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_bundle", REPO_ROOT / "scripts" / "check_bundle.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_bundle"] = module
    spec.loader.exec_module(module)
    return module


cb = _load()
EXCLUDE = "{corpus/**,tests/**,docs/**,evals/prompts/**,.github/**,.venv/**,node_modules/**}"


def _tree(root: Path, files: dict[str, int], exclude: str = EXCLUDE) -> None:
    (root / "vercel.json").write_text(
        json.dumps({"functions": {"index.py": {"excludeFiles": exclude}}}), encoding="utf-8"
    )
    for name, size in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)


GOOD_TREE = {
    "index.py": 10,
    "src/citebase/__init__.py": 10,
    "public/index.html": 10,
    "evals/results/a.json": 10,
    "evals/prompts/p.txt": 10,
    "traces/run.json": 10,
    "corpus/out/a.md": 10,
    "tests/test_a.py": 10,
    "docs/design.md": 10,
    **{f"data/index/{r}/chunks.json": 10 for r in cb.ROLES},
}


def test_the_real_bundle_passes_every_check() -> None:
    files = cb.bundle(REPO_ROOT)
    assert cb.check(files, REPO_ROOT) == []
    assert sum(size for _, size in files) < cb.LIMIT_BYTES


def test_the_real_bundle_has_the_four_role_indexes_and_leaves_out_the_corpus() -> None:
    names = [n for n, _ in cb.bundle(REPO_ROOT)]
    for role in cb.ROLES:
        assert f"data/index/{role}/chunks.json" in names
    assert "index.py" in names and any(n.startswith("public/") for n in names)
    assert not any(
        n.startswith(("corpus/", "tests/", "docs/", ".venv/", "node_modules/")) for n in names
    )


def test_a_synthetic_good_tree_passes_and_excluded_folders_are_dropped(tmp_path: Path) -> None:
    _tree(tmp_path, GOOD_TREE)
    files = cb.bundle(tmp_path)
    names = {n for n, _ in files}
    assert "corpus/out/a.md" not in names and "evals/prompts/p.txt" not in names
    assert {"traces/run.json", "evals/results/a.json", "public/index.html"} <= names
    assert cb.check(files, tmp_path) == []


def test_a_missing_exclude_is_reported(tmp_path: Path) -> None:
    _tree(tmp_path, GOOD_TREE, exclude="{tests/**,docs/**}")
    problems = cb.check(cb.bundle(tmp_path), tmp_path)
    assert any(p.startswith("corpus/ should be excluded") for p in problems)


def test_a_missing_role_index_is_reported(tmp_path: Path) -> None:
    files = {k: v for k, v in GOOD_TREE.items() if "compliance" not in k}
    _tree(tmp_path, files)
    problems = cb.check(cb.bundle(tmp_path), tmp_path)
    assert problems == ["data/index/compliance/ is not in the bundle"]


def test_an_over_excluding_glob_that_drops_results_or_traces_is_reported(tmp_path: Path) -> None:
    _tree(tmp_path, GOOD_TREE, exclude="{corpus/**,tests/**,docs/**,evals/**,traces/**}")
    problems = cb.check(cb.bundle(tmp_path), tmp_path)
    assert "evals/results/ is not in the bundle" in problems
    assert "traces/ holds files but none is in the bundle" in problems


def test_a_bundle_at_the_limit_is_reported(tmp_path: Path) -> None:
    _tree(tmp_path, {**GOOD_TREE, "data/big.bin": cb.LIMIT_BYTES})
    problems = cb.check(cb.bundle(tmp_path), tmp_path)
    assert any("the limit is" in p for p in problems)


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("corpus/**", "corpus/out/a.md", True),
        ("corpus/**", "corpusx/a.md", False),
        ("evals/prompts/**", "evals/results/a.json", False),
        ("*.md", "README.md", True),
        ("*.md", "docs/a.md", False),
        ("**/*.md", "docs/a.md", True),
        ("a?c", "abc", True),
    ],
)
def test_glob_rules(pattern: str, path: str, expected: bool) -> None:
    assert bool(cb.glob_to_regex(pattern).match(path)) is expected


def test_brace_expansion() -> None:
    assert cb.expand_braces("{a/**,b/**}") == ["a/**", "b/**"]
    assert cb.expand_braces("plain") == ["plain"]


def test_vercel_json_names_the_framework_and_the_entry_file() -> None:
    config = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert config["framework"] == "fastapi"
    assert list(config["functions"]) == ["index.py"]
    assert (REPO_ROOT / "index.py").is_file()


def _headers(source_regex_hits: str) -> dict[str, str]:
    config = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    for block in config["headers"]:
        # Vercel anchors a source pattern at both ends.
        if re.fullmatch(block["source"], source_regex_hits):
            return {h["key"]: h["value"] for h in block["headers"]}
    return {}


def test_pages_get_the_security_headers_and_the_api_is_not_given_the_page_policy() -> None:
    page = _headers("/index.html")
    assert page["X-Content-Type-Options"] == "nosniff"
    assert page["X-Frame-Options"] == "DENY"
    assert page["Referrer-Policy"] == "no-referrer"
    csp = page["Content-Security-Policy"]
    for directive in ("default-src 'self'", "script-src 'self'", "frame-ancestors 'none'"):
        assert directive in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    api = _headers("/api/search")
    assert api["X-Frame-Options"] == "DENY" and api["Referrer-Policy"] == "no-referrer"
    assert api["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    # the API middleware already sets nosniff; one rule per path avoids a doubled header
    assert "X-Content-Type-Options" not in api
    assert _headers("/") != {}


def test_the_pages_need_nothing_the_policy_forbids() -> None:
    """No inline script or style, no external origin in the HTML or the stylesheet."""
    html = (REPO_ROOT / "public" / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
    assert "<style" not in html and " style=" not in html and " onclick=" not in html
    # links to other sites are fine; loading a script, stylesheet or image from one is not
    assert not re.search(r"<(?:script|link|img|iframe|source)\b[^>]*(?:src|href)=\"https?://", html)
    css = (REPO_ROOT / "public" / "app.css").read_text(encoding="utf-8")
    assert "@import" not in css and not re.search(r"url\(\s*['\"]?https?:", css)
    for js in (REPO_ROOT / "public").rglob("*.js"):
        text = js.read_text(encoding="utf-8")
        assert not re.search(r"\beval\(", text) and "new Function(" not in text, js.name
        assert not re.search(r"setAttribute\(\s*[\"']style[\"']", text), js.name
