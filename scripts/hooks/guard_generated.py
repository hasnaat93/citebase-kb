"""PreToolUse hook: refuse edits to generated files (AC22).

Stdlib only, so it runs with any Python 3. Claude Code passes the tool call as JSON on stdin.
The script takes `tool_input.file_path`, resolves it (relative paths against CLAUDE_PROJECT_DIR),
and exits 2 with a message on stderr when the file is inside traces/, corpus/out/ or
data/index/. Exit 0 lets the edit through. A path outside the project is not this repo's
concern and is allowed.

Limit: this covers the Edit, Write and MultiEdit tools only. Writes made through the Bash tool
(sed -i, redirects) never reach it; settings.json adds best-effort Bash deny patterns for that.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path, PurePosixPath

PROTECTED: tuple[tuple[str, ...], ...] = (("traces",), ("corpus", "out"), ("data", "index"))
# Windows and macOS file systems ignore case by default, so compare folded there.
FOLD_CASE = sys.platform in ("win32", "darwin")


def _project_dir() -> Path:
    configured = os.environ.get("CLAUDE_PROJECT_DIR")
    return Path(configured) if configured else Path(__file__).resolve().parents[2]


def _real(path: Path) -> Path:
    return Path(os.path.realpath(path))


def _fold(part: str) -> str:
    return part.casefold() if FOLD_CASE else part


def _without_extended_prefix(file_path: str) -> str:
    """Windows accepts an extended-length (or device) prefix before a drive path and means the
    same file. The prefix may also be written with forward slashes (two slashes, a question mark
    or a dot, one more slash). Take it off so the folder check sees the ordinary path."""
    if sys.platform == "win32" and file_path[:4] in ("//?/", "//./"):
        file_path = file_path.replace("/", "\\")
    for prefix in ("\\\\?\\UNC\\", "\\\\.\\UNC\\"):
        if file_path.upper().startswith(prefix.upper()):
            return "\\\\" + file_path[len(prefix) :]
    for prefix in ("\\\\?\\", "\\\\.\\"):
        if file_path.startswith(prefix):
            return file_path[len(prefix) :]
    return file_path


def relative_posix(file_path: str, project: Path) -> PurePosixPath | None:
    """The file's path below the project as a posix path, or None when it is outside."""
    root = _real(project)
    target = Path(_without_extended_prefix(file_path))
    if not target.is_absolute():
        target = root / target
    target = _real(target)
    root_parts, target_parts = root.parts, target.parts
    inside = len(target_parts) >= len(root_parts) and all(
        _fold(a) == _fold(b) for a, b in zip(root_parts, target_parts, strict=False)
    )
    return PurePosixPath(*target_parts[len(root_parts) :]) if inside else None


def protected_prefix(relative: PurePosixPath) -> str | None:
    parts = tuple(p.casefold() if FOLD_CASE else p for p in relative.parts)
    for prefix in PROTECTED:
        if parts[: len(prefix)] == prefix:
            return "/".join(prefix) + "/"
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        sys.stderr.write("guard_generated: the tool input was not valid JSON, edit refused.\n")
        return 2
    tool_input = payload.get("tool_input") if isinstance(payload, dict) else None
    file_path = tool_input.get("file_path") if isinstance(tool_input, dict) else None
    if not isinstance(file_path, str) or not file_path:
        return 0
    relative = relative_posix(file_path, _project_dir())
    if relative is None:
        return 0
    prefix = protected_prefix(relative)
    if prefix is None:
        return 0
    sys.stderr.write(
        f"Blocked: {relative.as_posix()} is generated output ({prefix}). "
        "Regenerate it with the repo's own commands instead of editing it by hand.\n"
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
