"""Scrub environment strings out of traces and scan the repo for them (plan 6.5, AC17).

Owner: answer-safety worker. Patterns are built at RUN TIME from the current user name, home
directory, UUID-shaped session ids, 'sk-ant-' keys, drive-letter paths, /home/ and /Users/
paths, and emails other than the public one (hasnaat93@gmail.com), so this repo never contains
them. scrub_text() only touches environment fields; it must never change model text.
"""

from __future__ import annotations

from pathlib import Path

PUBLIC_EMAIL = "hasnaat93@gmail.com"


def scrub_patterns() -> list[tuple[str, str]]:
    """(name, regex) pairs built from the current environment."""
    raise NotImplementedError


def find_leaks(text: str) -> list[str]:
    """Names of the patterns that match text."""
    raise NotImplementedError


def scrub_text(text: str) -> str:
    raise NotImplementedError


def scan_paths(paths: list[Path]) -> dict[str, list[str]]:
    """file -> pattern names that matched. Used by tests/unit/test_scrub.py."""
    raise NotImplementedError
