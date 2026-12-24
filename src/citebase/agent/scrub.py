"""Scrub environment strings out of traces and scan the repo for them (plan 6.5, AC17).

Owner: answer-safety worker. Patterns are built at RUN TIME from the current user name, home
directory, UUID-shaped session ids, 'sk-ant-' keys, drive-letter paths, /home/ and /Users/
paths, and emails other than the public one (hasnaat93@gmail.com), so this repo never contains
them. scrub_text() only touches environment fields; it must never change model text.

Design notes:

* The user name is matched in path context only ('/<name>/', 'Users/<name>'), because the
  author's public name legitimately appears in LICENSE and the footer text.
* A path separator is any run of slashes and backslashes, so a path whose backslashes were
  doubled by JSON encoding is still found.
* Email addresses on the reserved example domains (example.com, example.org, example.net, and
  any .example, .test, .invalid or .localhost host) are allowed: they are invented by
  construction and the synthetic corpus may use them.
* Binary files are skipped.
"""

from __future__ import annotations

import getpass
import os
import re
from collections.abc import Iterable
from pathlib import Path

PUBLIC_EMAIL = "hasnaat93@gmail.com"

_SEP = r"[\\/]+"
_MIN_NAME_LENGTH = 3
_BINARY_SNIFF_BYTES = 8192

_EMAIL_LOCAL = r"[A-Za-z0-9._%+-]+"
_EMAIL_HOST = r"(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}"
_RESERVED_HOST = r"(?:[A-Za-z0-9-]+\.)*(?:example\.(?:com|org|net)|[A-Za-z0-9-]+\.(?:example|test|invalid|localhost))"
_EMAIL_ALLOWED = (
    rf"(?i:(?!{re.escape(PUBLIC_EMAIL)}(?![A-Za-z0-9-]))"
    rf"(?!{_EMAIL_LOCAL}@{_RESERVED_HOST}(?![A-Za-z0-9-])))"
)


def _user_names() -> list[str]:
    candidates = {Path.home().name}
    for getter in (getpass.getuser,):
        try:
            candidates.add(getter())
        except (KeyError, OSError):
            pass
    for key in ("USERNAME", "USER", "LOGNAME"):
        candidates.add(os.environ.get(key, ""))
    return sorted(
        {name.strip() for name in candidates if len(name.strip()) >= _MIN_NAME_LENGTH},
        key=str.casefold,
    )


def _home_string() -> str:
    return str(Path.home())


def _home_regex() -> str | None:
    """The home directory as a pattern that accepts either slash form and doubled slashes."""
    home = _home_string()
    parts = [p for p in re.split(r"[\\/]+", home) if p]
    if not parts:
        return None
    lead = _SEP if home[:1] in "\\/" else ""
    return lead + _SEP.join(re.escape(p) for p in parts)


def _rules() -> list[tuple[str, str, str]]:
    """(name, regex, replacement), most specific first. Built from the current environment."""
    rules: list[tuple[str, str, str]] = []
    home = _home_regex()
    if home:
        rules.append(("home_dir", rf"(?i)(?<![\w-]){home}(?![\w-])", "<home>"))
    for name in _user_names():
        escaped = re.escape(name)
        rules.append(("user_name_in_path", rf"(?i)(?<=[\\/]){escaped}(?=[\\/])", "<user>"))
        rules.append(("user_name_after_users", rf"(?i)(?<=Users[\\/]){escaped}(?![\w-])", "<user>"))
    rules += [
        (
            "uuid",
            r"(?i)(?<![0-9a-f-])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?![0-9a-f-])",
            "<uuid>",
        ),
        ("anthropic_key", r"sk-ant-[A-Za-z0-9_-]{8,}", "<key>"),
        ("drive_path", r"(?<![A-Za-z0-9])[A-Za-z]:[\\/][^\s\"'<>|]*", "<path>"),
        (
            "posix_home_path",
            r"(?<![\w.])/(?:home|Users)/[A-Za-z0-9._-]+(?:/[^\s\"'<>|]*)?",
            "<path>",
        ),
        (
            "email",
            rf"(?<![A-Za-z0-9._%+-]){_EMAIL_ALLOWED}{_EMAIL_LOCAL}@{_EMAIL_HOST}",
            "<email>",
        ),
    ]
    return rules


def scrub_patterns() -> list[tuple[str, str]]:
    """(name, regex) pairs built from the current environment."""
    return [(name, regex) for name, regex, _ in _rules()]


def find_leaks(text: str) -> list[str]:
    """Names of the patterns that match text, in pattern order, each once."""
    names: list[str] = []
    for name, regex in scrub_patterns():
        if name not in names and re.search(regex, text):
            names.append(name)
    return names


def scrub_text(text: str) -> str:
    """Replace environment strings with placeholders. Text without any is returned unchanged.

    Call it only on environment fields (working directory, tool output, error text, session
    ids), never on model text: a trace's model text must stay byte for byte as recorded.
    """
    for _, regex, replacement in _rules():
        text = re.sub(regex, replacement, text)
    return text


_BINARY_MAGIC = (b"%PDF-", b"PK\x03\x04", b"\x89PNG", b"\x93NUMPY")


def _is_binary(data: bytes) -> bool:
    """A NUL byte early on, or the magic bytes of a PDF, zip (DOCX, NPZ), PNG or NPY file.
    Compressed streams look like random text, so a raw scan of them would match by chance;
    tests scan the extracted text of the corpus files instead."""
    return b"\x00" in data[:_BINARY_SNIFF_BYTES] or data.startswith(_BINARY_MAGIC)


def scan_paths(paths: Iterable[Path]) -> dict[str, list[str]]:
    """file -> pattern names that matched. Used by tests/unit/test_scrub.py.

    Files that cannot be read and binary files are skipped; a file with no match is absent
    from the result.
    """
    rules = scrub_patterns()
    hits: dict[str, list[str]] = {}
    for path in paths:
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if _is_binary(data):
            continue
        text = data.decode("utf-8", errors="replace")
        matched = [name for name, regex in rules if re.search(regex, text)]
        if matched:
            hits[str(path)] = list(dict.fromkeys(matched))
    return hits
