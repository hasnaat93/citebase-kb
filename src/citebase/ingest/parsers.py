"""Parse a corpus file into pages and heading-tagged text (plan 3.4).

Owner: ingest worker. Contract: parse_file never needs the generator; it reads only the file.
The layout it relies on is written down in corpus/layout.py (label, control block, title, body).

Body text is every line after the title: headings and paragraphs. The control block, the title
and the page footers are not body text. `ParsedDoc.full_text` is the body lines joined by '\\n'
(across pages too), and every line keeps its offset into it.

Heading rule for PDF and TXT (no styles exist there): a line is a heading when it starts with a
number like '2' or '2.1', the number is one that can come next (the first child of the current
section or the next sibling of any open section), the title does not end with sentence
punctuation and the line is short (at most MAX_HEADING_CHARS). The number check alone is not
enough: a wrapped body line can start with '2 hours ...'. DOCX uses 'Heading n' styles and MD uses
'#' marks, so they need no rule.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from citebase.config import INVENTED_LABEL
from citebase.ingest.control_block import pairs_from_lines, parse_control_pairs
from citebase.models.docs import ControlBlock, SourceType

MAX_HEADING_CHARS = 90
BULLET_PREFIX = "- "
_NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)\s+(\S.*)$")
_MD_HEADING = re.compile(r"^(#{2,6})\s+(\S.*)$")
_DOCX_HEADING = re.compile(r"^Heading (\d+)$")
_CONTROL_LINES = 12  # len(CONTROL_KEYS)


@dataclass
class ParsedLine:
    text: str
    heading_level: int = 0  # 0 = body text; 1.. = heading depth from the number of dots or style
    heading_label: str = ""  # "2.1 Alarm thresholds" when heading_level > 0
    char_start: int = 0  # offset of this line in ParsedDoc.full_text
    # True for a PDF line that continues the previous line's paragraph (a wrapped line). Every
    # other line starts a paragraph, a bullet or a heading, so a sentence cannot run into it.
    joins_previous: bool = False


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


def next_heading_numbers(counters: Sequence[int]) -> set[tuple[int, ...]]:
    """Heading numbers that may follow a heading with the given counters: its first child and
    the next sibling at every open depth. Nothing yet seen means only '1'."""
    out: set[tuple[int, ...]] = {(*counters, 1)}
    for depth in range(1, len(counters) + 1):
        out.add((*counters[: depth - 1], counters[depth - 1] + 1))
    return out


def numbered_heading(line: str, counters: Sequence[int]) -> tuple[int, ...] | None:
    """The heading number of `line` if it is a numbered heading here, else None (pure function)."""
    match = _NUMBERED.match(line)
    if match is None or len(line) > MAX_HEADING_CHARS:
        return None
    if match.group(2).rstrip()[-1] in ".,;:!?":
        return None
    number = tuple(int(part) for part in match.group(1).split("."))
    return number if number in next_heading_numbers(counters) else None


def _read_text(path: Path) -> list[str]:
    raw = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return raw.split("\n")


def _split_title(source_type: SourceType, lines: list[str]) -> list[str]:
    """Drop blank lines at the start and the one title line that follows the control block."""
    rest = list(lines)
    while rest and not rest[0].strip():
        rest.pop(0)
    if not rest:
        raise ValueError(f"{source_type} file has no title after the control block")
    return rest[1:]


def _numbered_lines(body: list[str]) -> list[ParsedLine]:
    """TXT body: one paragraph or bullet per non-blank line, numbered headings by the rule."""
    counters: list[int] = []
    out: list[ParsedLine] = []
    for raw in body:
        text = raw.strip()
        if not text:
            continue
        number = numbered_heading(text, counters)
        if number is None:
            out.append(ParsedLine(text))
        else:
            counters = list(number)
            out.append(ParsedLine(text, len(number), text))
    return out


def _assemble(
    path: Path, source_type: SourceType, control: ControlBlock, pages: list[ParsedPage]
) -> ParsedDoc:
    parts: list[str] = []
    offset = 0
    for page in pages:
        for line in page.lines:
            line.char_start = offset
            parts.append(line.text)
            offset += len(line.text) + 1
    return ParsedDoc(path.name, source_type, control, pages, "\n".join(parts))


def _check_label(first_line: str, source_type: SourceType) -> None:
    if first_line.strip() != INVENTED_LABEL:
        raise ValueError(f"{source_type} file does not start with the synthetic-data label")


def parse_md(path: Path) -> ParsedDoc:
    lines = _read_text(path)
    _check_label(lines[0], "md")
    if len(lines) < 2 or lines[1].strip() != "---":
        raise ValueError("md file: the control block must start with '---' after the label")
    try:
        end = next(i for i in range(2, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise ValueError("md file: the control block is not closed by '---'") from None
    control = parse_control_pairs(pairs_from_lines(lines[2:end], "md"), "md")
    rest = lines[end + 1 :]
    while rest and not rest[0].strip():
        rest.pop(0)
    if not rest or not rest[0].startswith("# "):
        raise ValueError(f"{control.doc_id} (md): the title line '# Title' is missing")
    body: list[ParsedLine] = []
    for raw in rest[1:]:
        text = raw.strip()
        if not text:
            continue
        heading = _MD_HEADING.match(text)
        if heading is not None:
            level = len(heading.group(1)) - 1
            body.append(ParsedLine(heading.group(2).strip(), level, heading.group(2).strip()))
        elif text.startswith("# "):
            raise ValueError(f"{control.doc_id} (md): a second '# ' title line: {text[:40]!r}")
        else:
            body.append(ParsedLine(text))
    return _assemble(path, "md", control, [ParsedPage(None, body)])


def parse_txt(path: Path) -> ParsedDoc:
    lines = _read_text(path)
    _check_label(lines[0], "txt")
    rest = lines[1:]
    while rest and not rest[0].strip():
        rest.pop(0)
    control = parse_control_pairs(pairs_from_lines(rest[:_CONTROL_LINES], "txt"), "txt")
    body = _numbered_lines(_split_title("txt", rest[_CONTROL_LINES:]))
    return _assemble(path, "txt", control, [ParsedPage(None, body)])


def parse_docx(path: Path) -> ParsedDoc:
    from docx import Document

    doc = Document(str(path))
    if not doc.tables:
        raise ValueError("docx file has no control block table")
    rows = doc.tables[0].rows
    if len(rows) != _CONTROL_LINES or any(len(r.cells) != 2 for r in rows):
        raise ValueError(
            f"docx control block must be a table of {_CONTROL_LINES} rows and 2 columns"
        )
    lines = [f"{r.cells[0].text.strip()}: {r.cells[1].text.strip()}" for r in rows]
    control = parse_control_pairs(pairs_from_lines(lines, "docx"), "docx")
    body: list[ParsedLine] = []
    for para in doc.paragraphs:
        text = para.text.strip()
        style = para.style.name if para.style is not None and para.style.name else ""
        if not text or style == "Title":
            continue
        heading = _DOCX_HEADING.match(style)
        if heading is not None:
            body.append(ParsedLine(text, int(heading.group(1)), text))
        elif style.startswith("List"):
            body.append(ParsedLine(BULLET_PREFIX + text))
        else:
            body.append(ParsedLine(text))
    return _assemble(path, "docx", control, [ParsedPage(None, body)])


def _is_footer(line: str, page: int) -> bool:
    return line in (INVENTED_LABEL, f"{INVENTED_LABEL} Page {page}", f"Page {page}")


def parse_pdf(path: Path) -> ParsedDoc:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    per_page: list[list[str]] = []
    for number, page in enumerate(reader.pages, start=1):
        stripped = (ln.strip() for ln in (page.extract_text() or "").split("\n"))
        per_page.append([ln for ln in stripped if ln and not _is_footer(ln, number)])
    if not per_page:
        raise ValueError("pdf file has no pages")
    first = per_page[0]
    start = next((i for i, ln in enumerate(first) if ln.startswith("Doc ID:")), None)
    if start is None:
        raise ValueError("pdf file: no 'Doc ID:' line on page 1")
    control = parse_control_pairs(
        pairs_from_lines(first[start : start + _CONTROL_LINES], "pdf"), "pdf"
    )
    per_page[0] = first[start + _CONTROL_LINES :]
    pages: list[ParsedPage] = []
    counters: list[int] = []  # carried across pages: a section can continue on the next page
    for number, lines in enumerate(per_page, start=1):
        parsed = ParsedPage(number)
        previous_is_body = False
        for text in lines:
            heading = numbered_heading(text, counters)
            if heading is not None:
                counters = list(heading)
                parsed.lines.append(ParsedLine(text, len(heading), text))
                previous_is_body = False
                continue
            joins = previous_is_body and not text.startswith(BULLET_PREFIX)
            parsed.lines.append(ParsedLine(text, joins_previous=joins))
            previous_is_body = True
        pages.append(parsed)
    return _assemble(path, "pdf", control, pages)


def parse_file(path: Path) -> ParsedDoc:
    """Dispatch on suffix: .pdf (pypdf), .docx (python-docx), .md, .txt."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return parse_pdf(path)
    if suffix == ".docx":
        return parse_docx(path)
    if suffix == ".md":
        return parse_md(path)
    if suffix == ".txt":
        return parse_txt(path)
    raise ValueError(f"unsupported file type {path.suffix!r}: {path.name}")
