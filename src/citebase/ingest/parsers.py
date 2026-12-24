"""Parse a corpus file into pages and heading-tagged text (plan 3.4).

Owner: ingest worker. Contract: parse_file never needs the generator; it reads only the file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from citebase.models.docs import ControlBlock, SourceType


@dataclass
class ParsedLine:
    text: str
    heading_level: int = 0  # 0 = body text; 1.. = heading depth from the number of dots or style
    heading_label: str = ""  # "2.1 Alarm thresholds" when heading_level > 0


@dataclass
class ParsedPage:
    number: int | None  # 1-based for PDF, None for other formats
    lines: list[ParsedLine] = field(default_factory=list)


@dataclass
class ParsedDoc:
    source_file: str  # file name only
    source_type: SourceType
    control: ControlBlock
    pages: list[ParsedPage]
    full_text: str  # concatenation used for char offsets


def parse_file(path: Path) -> ParsedDoc:
    """Dispatch on suffix: .pdf (pypdf), .docx (python-docx), .md, .txt."""
    raise NotImplementedError
