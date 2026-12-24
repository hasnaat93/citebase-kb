"""Scrub patterns and the repo scan (plan 6.5, AC17).

Patterns come from the current environment at run time. Every bad string in this file is
assembled from pieces, so the file itself holds no user name, home path, drive path, address,
session id or key and passes its own scan.
"""

from __future__ import annotations

import json
import subprocess
import uuid
from pathlib import Path

import pytest

from citebase.agent import scrub
from citebase.agent.scrub import PUBLIC_EMAIL, find_leaks, scan_paths, scrub_patterns, scrub_text

BACK = chr(92)
SKIPPED_FOLDERS = {".git", ".venv", "node_modules", "__pycache__", ".mypy_cache", ".ruff_cache"}


def user_name() -> str:
    names = [n for n in scrub._user_names() if n]
    assert names, "the scrub test needs a user name in the environment"
    return names[0]


def home_dir() -> str:
    return str(Path.home())


def bad_strings() -> dict[str, str]:
    """Pattern name -> a string that must be flagged as that pattern."""
    name = user_name()
    return {
        "home_dir": f"cwd={home_dir()}",
        "user_name_in_path": f"opened /x/{name}/notes.txt",
        "user_name_after_users": f"in Users{BACK}{name}",
        "uuid": f"session {uuid.UUID(int=0x1234567890ABCDEF1234567890ABCDEF)}",
        "anthropic_key": "key=" + "sk-ant-" + "a1b2c3d4e5f6g7h8",
        "drive_path": "file " + "Z" + ":" + BACK + "work" + BACK + "x.txt",
        "posix_home_path": "path " + "/home" + "/" + "someone" + "/proj",
        "email": "mail " + "someone" + "@" + "corp.io",
    }


@pytest.mark.parametrize("pattern", sorted(bad_strings()))
def test_each_pattern_flags_its_bad_string(pattern: str) -> None:
    assert pattern in find_leaks(bad_strings()[pattern])


def test_every_pattern_has_a_positive_control() -> None:
    assert {name for name, _ in scrub_patterns()} <= set(bad_strings())


def test_json_escaped_paths_are_found_too() -> None:
    escaped = json.dumps({"cwd": home_dir()})
    assert BACK * 2 in escaped or "/" in escaped
    assert "home_dir" in find_leaks(escaped)


def test_public_things_are_not_flagged() -> None:
    name = user_name()
    clean = [
        PUBLIC_EMAIL,
        f"Contact {PUBLIC_EMAIL.upper()}",
        "a" + "@" + "example.com",
        "b" + "@" + "mail.example.org",
        "c" + "@" + "depot.test",
        f"Portfolio project by {name} \u00b7 synthetic data",
        f"Copyright (c) 2026 {name}",
        "https://github.com/hasnaat93/citebase-kb",
        "see KB-018, section 2.1, p_ab12cd34 and v2",
        "version 3.12.1 and node@24.1.0",
        "sk-ant-... placeholder",
        "Restart within 10 min.",
    ]
    for text in clean:
        assert find_leaks(text) == [], text


def test_user_name_only_counts_in_path_context() -> None:
    name = user_name()
    assert find_leaks(f"{name} wrote this") == []
    assert find_leaks(f"/data/{name}/x") != []
    assert find_leaks(f"{BACK}data{BACK}{name}{BACK}x") != []


def test_scrub_text_removes_what_find_leaks_finds() -> None:
    dirty = " | ".join(bad_strings().values()) + " | " + json.dumps(home_dir())
    assert find_leaks(dirty)
    clean = scrub_text(dirty)
    assert find_leaks(clean) == []
    assert user_name() not in clean
    assert "<home>" in clean and "<uuid>" in clean and "<key>" in clean and "<email>" in clean


def test_scrub_text_leaves_other_text_untouched() -> None:
    model_text = (
        'Staff must restart the compressor within 10 min. {"quote": "door-open"} '
        f"Contact {PUBLIC_EMAIL}; see https://example.org/a and KB-018."
    )
    assert scrub_text(model_text) == model_text
    assert scrub_text("") == ""


def test_scrub_text_keeps_the_rest_of_a_path() -> None:
    assert scrub_text(f"{home_dir()}/proj/traces/r1.json") == "<home>/proj/traces/r1.json"


def test_scan_paths_flags_a_planted_bad_string(tmp_path: Path) -> None:
    """Positive control: the scanner must be able to fail."""
    bad = tmp_path / "bad.txt"
    bad.write_text("log line\n" + bad_strings()["home_dir"] + "\n", encoding="utf-8")
    good = tmp_path / "good.txt"
    good.write_text("nothing to see\n", encoding="utf-8")
    hits = scan_paths([bad, good])
    assert list(hits) == [str(bad)]
    assert "home_dir" in hits[str(bad)]


def test_scan_paths_skips_binary_and_missing_files(tmp_path: Path) -> None:
    binary = tmp_path / "blob.bin"
    binary.write_bytes(b"\x00\x01" + bad_strings()["uuid"].encode())
    assert scan_paths([binary, tmp_path / "missing.txt"]) == {}


def test_scan_paths_skips_pdf_and_zip_by_their_magic_bytes(tmp_path: Path) -> None:
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4\n" + bad_strings()["uuid"].encode())
    docx = tmp_path / "a.docx"
    docx.write_bytes(b"PK\x03\x04" + bad_strings()["uuid"].encode())
    assert scan_paths([pdf, docx]) == {}


def extracted_text(path: Path) -> str:
    """Text a reader of a PDF or DOCX would see, plus its metadata."""
    if path.suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        meta = " ".join(str(v) for v in (reader.metadata or {}).values())
        return meta + "\n" + "\n".join(page.extract_text() or "" for page in reader.pages)
    from docx import Document

    doc = Document(str(path))
    props = doc.core_properties
    meta = " ".join(
        str(v) for v in (props.author, props.last_modified_by, props.title, props.comments)
    )
    cells = [cell.text for table in doc.tables for row in table.rows for cell in row.cells]
    return meta + "\n" + "\n".join([p.text for p in doc.paragraphs] + cells)


def test_extracted_text_scan_can_fail(tmp_path: Path) -> None:
    from docx import Document

    doc = Document()
    doc.add_paragraph("mail " + "someone" + "@" + "corp.io")
    doc.core_properties.author = user_name()
    path = tmp_path / "probe.docx"
    doc.save(str(path))
    assert "email" in find_leaks(extracted_text(path))
    doc = Document()
    doc.core_properties.author = home_dir()
    other = tmp_path / "meta.docx"
    doc.save(str(other))
    assert find_leaks(extracted_text(other))


def test_generated_corpus_text_and_metadata_hold_no_personal_string(repo_root: Path) -> None:
    files = sorted((repo_root / "corpus" / "out").glob("*"))
    files = [f for f in files if f.suffix in (".pdf", ".docx")]
    assert files, "no PDF or DOCX in corpus/out, so the scan would pass for the wrong reason"
    leaks = {f.name: find_leaks(extracted_text(f)) for f in files}
    assert {name: found for name, found in leaks.items() if found} == {}


def repo_files(repo_root: Path) -> list[Path]:
    """Tracked files and untracked files that git would not ignore, plus traces/."""
    try:
        listing = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=repo_root,
            capture_output=True,
            check=True,
            timeout=60,
        ).stdout.decode("utf-8")
        names = [n for n in listing.split("\0") if n]
    except (OSError, subprocess.SubprocessError):
        names = [
            p.relative_to(repo_root).as_posix()
            for p in repo_root.rglob("*")
            if p.is_file() and not SKIPPED_FOLDERS & set(p.relative_to(repo_root).parts)
        ]
    files = {repo_root / n for n in names}
    traces = repo_root / "traces"
    if traces.is_dir():
        files |= {p for p in traces.rglob("*") if p.is_file()}
    return sorted(p for p in files if p.is_file())


def test_repository_files_hold_no_personal_string(repo_root: Path) -> None:
    files = repo_files(repo_root)
    assert files, "the scan found no files, so it would pass for the wrong reason"
    assert any(p.name == "scrub.py" for p in files)
    hits = scan_paths(files)
    shown = {Path(f).relative_to(repo_root).as_posix(): names for f, names in hits.items()}
    assert shown == {}


@pytest.fixture
def posix_environment(monkeypatch: pytest.MonkeyPatch) -> str:
    """A Linux-shaped environment (home under /home), as on CI, whatever this machine is."""
    name = "someone"
    monkeypatch.setattr(scrub, "_home_string", lambda: "/" + "home" + "/" + name)
    monkeypatch.setattr(scrub, "_user_names", lambda: [name])
    return name


def test_posix_home_keeps_its_leading_slash_when_scrubbed(posix_environment: str) -> None:
    home = "/" + "home" + "/" + posix_environment
    assert "home_dir" in find_leaks(f"cwd={home}/proj")
    assert scrub_text(f"cwd={home}/proj/traces/r1.json") == "cwd=<home>/proj/traces/r1.json"
    assert scrub_text(json.dumps({"cwd": home})) == '{"cwd": "<home>"}'
    assert find_leaks(scrub_text(f"{home} and {home}/a")) == []


def test_a_single_component_home_is_still_covered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scrub, "_home_string", lambda: "/" + "operator")
    monkeypatch.setattr(scrub, "_user_names", lambda: ["operator"])
    assert "home_dir" in find_leaks("cwd=/" + "operator/work")
    assert scrub_text("cwd=/" + "operator/work") == "cwd=<home>/work"
    assert find_leaks("an operator walked in") == []


def test_a_longer_folder_name_is_not_mistaken_for_the_home(posix_environment: str) -> None:
    assert "home_dir" not in find_leaks("/" + "home" + "/" + posix_environment + "-shared/x")
