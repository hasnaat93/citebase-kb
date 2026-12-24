"""Control block parsing, shared by all four formats (plan 3.4). Owner: ingest worker."""

from __future__ import annotations

from citebase.config import CONTROL_KEYS  # noqa: F401  (same keys, same order, all formats)
from citebase.models.docs import ControlBlock, SourceType


def parse_control_pairs(pairs: dict[str, str], source_type: SourceType) -> ControlBlock:
    """Turn {"Doc ID": "KB-001", ...} (keys exactly CONTROL_KEYS) into a ControlBlock.
    Dates are ISO (YYYY-MM-DD) or blank. Lists (Supersedes, Superseded by, Access groups) are
    comma separated. Raises ValueError with a plain message on a missing key or bad value."""
    raise NotImplementedError
