"""PreToolUse hook that guards generated files (AC22).

The script runs as a real subprocess, as Claude Code runs it. Every path spelling is built at
run time from the temporary project, so the test holds no machine-specific path. Windows
spellings (backslashes, a drive letter in either case) only exist on Windows; on other
systems a backslash is an ordinary file name character, so those cases are skipped there.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / "scripts" / "hooks" / "guard_generated.py"
ON_WINDOWS = os.name == "nt"
CASE_INSENSITIVE = sys.platform in ("win32", "darwin")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    for folder in ("src", "traces", "corpus/out", "data/index/support", "tests"):
        (root / folder).mkdir(parents=True)
    return root


def run_hook(
    project: Path | None,
    file_path: str | None,
    raw_stdin: str | None = None,
    tool_input: object = None,
) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    if project is not None:
        env["CLAUDE_PROJECT_DIR"] = str(project)
    if raw_stdin is None:
        payload = {"tool_name": "Write", "tool_input": tool_input or {"file_path": file_path}}
        raw_stdin = json.dumps(payload)
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=raw_stdin,
        capture_output=True,
        text=True,
        env=env,
        cwd=project.parent if project else None,
        timeout=30,
        check=False,
    )


@pytest.mark.parametrize(
    "relative",
    [
        "traces/r1.json",
        "traces/sub/deep/r1.json",
        "./traces/r1.json",
        "corpus/out/KB-001.pdf",
        "data/index/support/bm25.json",
        "src/../traces/r1.json",
        "tests/../../proj/traces/r1.json",
        "traces",
    ],
)
def test_relative_paths_to_generated_folders_are_blocked(project: Path, relative: str) -> None:
    result = run_hook(project, relative)
    assert result.returncode == 2, result.stderr
    assert "generated output" in result.stderr


@pytest.mark.parametrize(
    "relative",
    [
        "src/citebase/config.py",
        "traces/../src/a.py",
        "traces_old/r1.json",
        "src/traces.py",
        "src/traces/x.py",
        "corpus/spec.py",
        "corpus/output/x",
        "corpus/out.txt",
        "data/index.json",
        "data/other/x",
        "tests/unit/test_hook.py",
    ],
)
def test_other_paths_are_allowed(project: Path, relative: str) -> None:
    result = run_hook(project, relative)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


def test_absolute_path_with_forward_slashes(project: Path) -> None:
    blocked = (project / "traces" / "r1.json").as_posix()
    allowed = (project / "src" / "a.py").as_posix()
    assert run_hook(project, blocked).returncode == 2
    assert run_hook(project, allowed).returncode == 0


def test_absolute_native_path_and_dotdot(project: Path) -> None:
    assert (
        run_hook(project, str(project / "data" / "index" / "support" / "vec.npz")).returncode == 2
    )
    dotted = str(project / "src" / ".." / "corpus" / "out" / "KB-002.md")
    assert run_hook(project, dotted).returncode == 2
    back_inside = str(project / "traces" / ".." / "src" / "a.py")
    assert run_hook(project, back_inside).returncode == 0


@pytest.mark.skipif(not ON_WINDOWS, reason="backslash paths and drive letters are Windows only")
def test_windows_backslashes_with_a_drive_letter_in_either_case(project: Path) -> None:
    native = str(project / "traces" / "r1.json")
    assert "\\" in native and native[1] == ":"
    flipped = native[0].swapcase() + native[1:]
    assert flipped[0] != native[0]
    for spelling in (native, flipped, native.upper(), native.lower()):
        assert run_hook(project, spelling).returncode == 2, spelling
    mixed = native.replace("\\traces\\", "\\TRACES\\")
    assert run_hook(project, mixed).returncode == 2
    allowed = str(project / "src" / "a.py")
    assert run_hook(project, allowed).returncode == 0
    assert run_hook(project, allowed.upper()).returncode == 0


@pytest.mark.skipif(not ON_WINDOWS, reason="backslash paths and drive letters are Windows only")
def test_windows_extended_length_prefixes_do_not_hide_a_generated_folder(project: Path) -> None:
    bs = chr(92)
    for prefix in (bs * 2 + "?" + bs, bs * 2 + "." + bs):
        assert run_hook(project, prefix + str(project / "traces" / "r1.json")).returncode == 2
        assert run_hook(project, prefix + str(project / "corpus" / "out" / "a.md")).returncode == 2
        assert run_hook(project, prefix + str(project / "src" / "a.py")).returncode == 0


@pytest.mark.skipif(not ON_WINDOWS, reason="backslash paths and drive letters are Windows only")
def test_forward_slash_extended_prefixes_do_not_hide_a_generated_folder(project: Path) -> None:
    for prefix in ("//?/", "//./"):
        for folder in (("traces", "r1.json"), ("corpus", "out", "a.md"), ("data", "index", "m")):
            path = prefix + (project.joinpath(*folder)).as_posix()
            assert run_hook(project, path).returncode == 2, path
        assert run_hook(project, prefix + (project / "src" / "a.py").as_posix()).returncode == 0


def test_the_extended_prefix_is_stripped_before_the_path_is_read() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "guard_generated",
        Path(__file__).resolve().parents[2] / "scripts" / "hooks" / "guard_generated.py",
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    bs = chr(92)
    strip = module._without_extended_prefix
    assert (
        strip(bs * 2 + "?" + bs + "C:" + bs + "p" + bs + "traces")
        == "C:" + bs + "p" + bs + "traces"
    )
    assert strip(bs * 2 + "." + bs + "C:" + bs + "x") == "C:" + bs + "x"
    assert strip(bs * 2 + "?" + bs + "UNC" + bs + "srv" + bs + "sh") == bs * 2 + "srv" + bs + "sh"
    assert strip("src/a.py") == "src/a.py" and strip("C:" + bs + "x") == "C:" + bs + "x"


@pytest.mark.skipif(not ON_WINDOWS, reason="backslash paths and drive letters are Windows only")
def test_windows_relative_path_with_backslashes(project: Path) -> None:
    assert run_hook(project, "corpus\\out\\KB-001.pdf").returncode == 2
    assert run_hook(project, "src\\..\\traces\\r1.json").returncode == 2
    assert run_hook(project, "src\\a.py").returncode == 0


def test_letter_case_follows_the_file_system(project: Path) -> None:
    result = run_hook(project, "TRACES/r1.json")
    assert result.returncode == (2 if CASE_INSENSITIVE else 0)


def test_paths_outside_the_project_are_allowed(project: Path) -> None:
    outside = project.parent / "other" / "traces" / "r1.json"
    sibling = project.parent / "proj-copy" / "traces" / "r1.json"  # shares a name prefix
    assert run_hook(project, str(outside)).returncode == 0
    assert run_hook(project, str(sibling)).returncode == 0
    assert run_hook(project, "../other/traces/r1.json").returncode == 0


def test_symlink_into_a_generated_folder_is_followed(project: Path) -> None:
    link = project / "shortcut"
    try:
        link.symlink_to(project / "traces", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are not available here")
    assert run_hook(project, "shortcut/r1.json").returncode == 2
    assert run_hook(project, str(link / "r1.json")).returncode == 2


def test_message_names_the_relative_path_only(project: Path) -> None:
    result = run_hook(project, str(project / "traces" / "r1.json"))
    assert "traces/r1.json" in result.stderr
    assert str(project.parent) not in result.stderr


def test_without_project_dir_the_repo_that_holds_the_script_is_used() -> None:
    assert run_hook(None, "traces/r1.json").returncode == 2
    assert run_hook(None, "src/citebase/config.py").returncode == 0


def test_unreadable_input_is_refused_and_missing_path_is_ignored(project: Path) -> None:
    assert run_hook(project, None, raw_stdin="not json").returncode == 2
    assert run_hook(project, None, raw_stdin="").returncode == 2
    assert run_hook(project, None, raw_stdin="[]").returncode == 0
    assert run_hook(project, None, raw_stdin='{"tool_name": "Bash"}').returncode == 0
    assert run_hook(project, None, tool_input={"command": "ls"}).returncode == 0
    assert run_hook(project, None, tool_input={"file_path": 5}).returncode == 0
    assert run_hook(project, None, tool_input={"file_path": ""}).returncode == 0


def test_settings_json_wires_the_hook_and_denies_env_reads() -> None:
    settings = json.loads(
        (HOOK.parents[2] / ".claude" / "settings.json").read_text(encoding="utf-8")
    )
    entry = settings["hooks"]["PreToolUse"][0]
    assert entry["matcher"] == "Edit|Write|MultiEdit"
    command = entry["hooks"][0]["command"]
    assert "scripts/hooks/guard_generated.py" in command
    assert (HOOK.parents[2] / "scripts" / "hooks" / "guard_generated.py").is_file()
    deny = settings["permissions"]["deny"]
    assert "Read(./.env)" in deny
    for folder in ("traces", "corpus/out", "data/index"):
        assert any(rule.startswith("Bash(rm ") and folder in rule for rule in deny)
