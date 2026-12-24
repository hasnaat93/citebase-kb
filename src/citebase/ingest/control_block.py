"""Control block parsing, shared by all four formats (plan 3.4). Owner: ingest worker.

Every file starts with the same twelve 'Key: value' pairs (CONTROL_KEYS, same order). The format
parsers only find the pairs; this module turns them into a validated ControlBlock.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date

from pydantic import ValidationError

from citebase.config import CONTROL_KEYS, DOC_ID_RE, GROUPS
from citebase.models.docs import ControlBlock, SourceType

STATUSES = ("current", "superseded", "draft")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def pairs_from_lines(lines: Iterable[str], source_type: SourceType) -> dict[str, str]:
    """Read 'Key: value' lines that must carry CONTROL_KEYS in order, one line per key.

    A key is matched as a prefix ('Title: Postmortem: Gateway' keeps its inner colon). An empty
    value is a line that ends right after the colon."""
    got = [ln.rstrip() for ln in lines]
    pairs: dict[str, str] = {}
    for i, key in enumerate(CONTROL_KEYS):
        if i >= len(got):
            raise ValueError(f"{source_type} control block ends before '{key}'")
        line = got[i]
        if not line.startswith(key + ":"):
            raise ValueError(
                f"{source_type} control block: expected '{key}:' as entry {i + 1}, got {line[:40]!r}"
            )
        pairs[key] = line[len(key) + 1 :].strip()
    if len(got) > len(CONTROL_KEYS):
        raise ValueError(f"{source_type} control block has more than {len(CONTROL_KEYS)} entries")
    return pairs


def _date(pairs: dict[str, str], key: str, where: str) -> date | None:
    value = pairs[key]
    if not value:
        return None
    if not _ISO_DATE.match(value):
        raise ValueError(f"{where}: '{key}' must be a date like 2025-01-31, got {value!r}")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{where}: '{key}' is not a real date: {value!r}") from None


def _items(pairs: dict[str, str], key: str, where: str) -> list[str]:
    value = pairs[key]
    if not value:
        return []
    items = [part.strip() for part in value.split(",")]
    if any(not item for item in items):
        raise ValueError(f"{where}: '{key}' has an empty item: {value!r}")
    if len(set(items)) != len(items):
        raise ValueError(f"{where}: '{key}' lists an item twice: {value!r}")
    return items


def parse_control_pairs(pairs: dict[str, str], source_type: SourceType) -> ControlBlock:
    """Turn {"Doc ID": "KB-001", ...} (keys exactly CONTROL_KEYS) into a ControlBlock.
    Dates are ISO (YYYY-MM-DD) or blank. Lists (Supersedes, Superseded by, Access groups) are
    comma separated. Raises ValueError with a plain message on a missing key or bad value."""
    missing = [k for k in CONTROL_KEYS if k not in pairs]
    if missing:
        raise ValueError(f"{source_type} control block is missing: {', '.join(missing)}")
    extra = sorted(k for k in pairs if k not in CONTROL_KEYS)
    if extra:
        raise ValueError(f"{source_type} control block has unknown keys: {', '.join(extra)}")
    doc_id = pairs["Doc ID"]
    if not re.match(DOC_ID_RE, doc_id):
        raise ValueError(
            f"{source_type} control block: 'Doc ID' must look like KB-001, got {doc_id!r}"
        )
    where = f"{doc_id} ({source_type})"
    for key in ("Title", "Family", "Version"):
        if not pairs[key]:
            raise ValueError(f"{where}: '{key}' must not be empty")
    status = pairs["Status"]
    if status not in STATUSES:
        raise ValueError(f"{where}: 'Status' must be one of {', '.join(STATUSES)}, got {status!r}")
    effective_from = _date(pairs, "Effective from", where)
    effective_to = _date(pairs, "Effective to", where)
    review_due = _date(pairs, "Review due", where)
    if effective_from and effective_to and effective_to < effective_from:
        raise ValueError(f"{where}: 'Effective to' is before 'Effective from'")
    relations: dict[str, list[str]] = {}
    for key in ("Supersedes", "Superseded by"):
        relations[key] = _items(pairs, key, where)
        for item in relations[key]:
            if not re.match(DOC_ID_RE, item):
                raise ValueError(f"{where}: '{key}' has a bad document id {item!r}")
            if item == doc_id:
                raise ValueError(f"{where}: '{key}' names the document itself")
    groups = _items(pairs, "Access groups", where)
    if not groups:
        raise ValueError(f"{where}: 'Access groups' must name at least one group")
    for group in groups:
        if group not in GROUPS:
            raise ValueError(
                f"{where}: unknown access group {group!r}; known groups are {', '.join(GROUPS)}"
            )
    try:
        return ControlBlock.model_validate(
            {
                "doc_id": doc_id,
                "title": pairs["Title"],
                "family": pairs["Family"],
                "version": pairs["Version"],
                "status": status,
                "effective_from": effective_from,
                "effective_to": effective_to,
                "owner": pairs["Owner"],
                "review_due": review_due,
                "supersedes": tuple(relations["Supersedes"]),
                "superseded_by": tuple(relations["Superseded by"]),
                "access_groups": tuple(groups),
            }
        )
    except ValidationError as exc:  # only reachable if the checks above drift from the model
        raise ValueError(f"{where}: control block rejected: {exc.errors()[0]['msg']}") from exc
