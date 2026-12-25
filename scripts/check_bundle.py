"""List what the hosted function would include and check its size and contents.

    python scripts/check_bundle.py [--root DIR] [--list]

The function ships every file that `vercel.json` does not exclude (`functions.<entry>.excludeFiles`),
leaving out the virtual environment, `node_modules`, `.git` and everything the repository ignores.
The Vercel CLI is not available here, so this applies the same glob rules itself. Checks:

* the total size is under 100 MB;
* the role folders under `data/index/`, `public/`, `evals/results/` and (when it holds files)
  `traces/` are in the bundle;
* `corpus/`, `tests/` and `docs/` are not;
* `index.py` and the `src/citebase` package are.

Exit status 1 when a check fails.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIMIT_BYTES = 100 * 1000 * 1000
ENTRY = "index.py"
ROLES = ("support", "engineer", "ops_manager", "compliance")
ALWAYS_SKIPPED = {".venv", "node_modules", ".git"}
CACHE_DIRS = {"__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache"}


def expand_braces(pattern: str) -> list[str]:
    """`{a,b}/x` -> [`a/x`, `b/x`]. Nested braces are expanded from the inside out."""
    match = re.search(r"\{([^{}]*)\}", pattern)
    if not match:
        return [pattern]
    out: list[str] = []
    for option in match.group(1).split(","):
        out += expand_braces(pattern[: match.start()] + option + pattern[match.end() :])
    return out


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """`**` crosses folders, `*` and `?` do not, everything else is literal."""
    out = ""
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + "$")


def exclude_patterns(root: Path) -> list[re.Pattern[str]]:
    config = json.loads((root / "vercel.json").read_text(encoding="utf-8"))
    raw = config["functions"][ENTRY]["excludeFiles"]
    return [glob_to_regex(p.strip()) for p in expand_braces(raw) if p.strip()]


def candidate_files(root: Path) -> list[str]:
    """Repository files as posix paths: tracked, plus untracked ones that are not ignored."""
    try:
        run = subprocess.run(
            ["git", "ls-files", "-co", "--exclude-standard", "-z"],
            cwd=root,
            capture_output=True,
            check=True,
            timeout=60,
        )
        names = [n for n in run.stdout.decode("utf-8").split("\0") if n]
    except (OSError, subprocess.SubprocessError):
        names = [
            p.relative_to(root).as_posix()
            for p in root.rglob("*")
            if p.is_file() and not (set(p.relative_to(root).parts) & CACHE_DIRS)
        ]
    return sorted(
        n for n in names if not (set(n.split("/")) & ALWAYS_SKIPPED) and (root / n).is_file()
    )


def bundle(root: Path = ROOT) -> list[tuple[str, int]]:
    """(path, size in bytes) of every file the function includes."""
    patterns = exclude_patterns(root)
    return [
        (name, (root / name).stat().st_size)
        for name in candidate_files(root)
        if not any(p.match(name) for p in patterns)
    ]


def check(files: list[tuple[str, int]], root: Path = ROOT) -> list[str]:
    """Failure messages; an empty list means every check passed."""
    names = [n for n, _ in files]
    problems: list[str] = []
    total = sum(size for _, size in files)
    if total >= LIMIT_BYTES:
        problems.append(f"bundle is {total} bytes, the limit is {LIMIT_BYTES}")
    for role in ROLES:
        if not any(n.startswith(f"data/index/{role}/") for n in names):
            problems.append(f"data/index/{role}/ is not in the bundle")
    for folder in ("public", "evals/results"):
        if not any(n.startswith(folder + "/") for n in names):
            problems.append(f"{folder}/ is not in the bundle")
    for folder in ("corpus", "tests", "docs"):
        leaked = [n for n in names if n.startswith(folder + "/")]
        if leaked:
            problems.append(f"{folder}/ should be excluded but {len(leaked)} file(s) are included")
    if ENTRY not in names:
        problems.append(f"{ENTRY} is not in the bundle")
    if not any(n.startswith("src/citebase/") for n in names):
        problems.append("src/citebase/ is not in the bundle")
    on_disk = [n for n in candidate_files(root) if n.startswith("traces/")]
    if on_disk and not any(n.startswith("traces/") for n in names):
        problems.append("traces/ holds files but none is in the bundle")
    return problems


def summary(files: list[tuple[str, int]]) -> str:
    total = sum(size for _, size in files)
    by_top: dict[str, int] = {}
    for name, size in files:
        top = name.split("/", 1)[0] if "/" in name else "(root files)"
        by_top[top] = by_top.get(top, 0) + size
    lines = [f"{len(files)} files, {total / 1e6:.2f} MB (limit {LIMIT_BYTES / 1e6:.0f} MB)"]
    for top, size in sorted(by_top.items(), key=lambda kv: -kv[1]):
        lines.append(f"  {top:<16}{size / 1e6:8.2f} MB")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--list", action="store_true", help="print every included file")
    args = ap.parse_args(argv)
    files = bundle(args.root)
    if args.list:
        for name, size in files:
            print(f"{size:10d}  {name}")
    print(summary(files))
    problems = check(files, args.root)
    for problem in problems:
        print(f"FAIL  {problem}")
    if not problems:
        print("ok: under the limit, expected folders in, corpus, tests and docs out")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
