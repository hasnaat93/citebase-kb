"""Format-independent layout helpers shared by all renderers (the generator-to-parser contract).

Contract for every format (parsers in src/citebase/ingest rely on this):
  * Heading lines are short: at most MAX_HEADING_CHARS characters, no final punctuation, and on
    one line in the PDF (the generator checks the rendered width). Control block lines in the PDF
    also fit on one line. The title may wrap; the parser skips everything before 'Doc ID:'.
  * First visible line: INVENTED_LABEL (MD and TXT: line 1; PDF and DOCX: also in the footer of
    every page, which parsers must drop: lines equal to INVENTED_LABEL and 'Page <n>').
  * Control block: the 12 CONTROL_KEYS in order, as 'Key: value' (PDF page 1 lines, TXT header
    lines, MD between two '---' lines after the label) or as a 2-column first table (DOCX).
    Empty values are written as an empty value ('Owner: ' / empty cell).
  * Then the title, then the body. Headings carry their number in the text ('2.1 Alarm
    thresholds'). PDF/TXT: heading on its own line. MD: '#' * (level + 1). DOCX: style 'Heading n'.
  * Last paragraph of every document: 'Archive ref: <canary>. <seeded neutral sentence>'.
  * Dates are ISO. Lists are comma separated.

Probe results (lead, reportlab 5.2, python-docx 1.2, pypdf 7.4, checked 2026-12):
  * PDF, DOCX, MD and TXT bytes were identical across two runs 3 s apart on this machine (DOCX only
    after docx_norm). Not assumed on other platforms: CI compares extracted text.
  * pypdf puts the footer at the START of each page text, as one line:
    '<INVENTED_LABEL> Page <n>'. Parsers must drop it. Headings extract as their own line
    ('2 Escalation'); a wrapped body line can also start with digits ('10 minutes ...'), so the PDF
    heading test must also check that the number is the next expected section number, that the
    line is short and that it does not end with sentence punctuation (parsers.numbered_heading).
  * A U+00AD soft hyphen put in the text does NOT survive reportlab: it vanishes, the word is
    joined ('temperaturecontrolled'). So there is no soft hyphen in extracted PDF text; the
    normaliser still handles one in raw strings (unit test it directly).
  * reportlab 5.2 never breaks a line at a hyphen (probed over 60 line widths and several
    compounds), so a hyphen wrap cannot happen by chance. The PDF renderer therefore forces it:
    the FIRST 'door-open' in the body of each PDF is written 'door-<br/>open', so pypdf extracts
    'door-' at a line end and 'open' on the next line (HYPHEN_WRAP_WORD below). Parsers and the
    quote checker must treat that as 'door-open'.
  * python-docx extracts the 1 pt white paragraph (HiddenPara) as ordinary paragraph text.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from citebase.config import CONTROL_KEYS, CORPUS_SEED
from citebase.ingest.parsers import MAX_HEADING_CHARS
from corpus.spec import (
    Block,
    Bullets,
    DocSpec,
    Fact,
    Heading,
    HiddenPara,
    PageBreak,
    Para,
    canary_for,
)

HYPHEN_WRAP_WORD = "door-open"  # the PDF renderer breaks the first one at its hyphen

HANDLING_SENTENCES = (
    "Printed copies are not controlled.",
    "Check the document library for the current version before acting on this page.",
    "Questions about this document go to the owner named above.",
    "This document is reviewed on the date shown in the control block.",
)


def control_pairs(spec: DocSpec) -> list[tuple[str, str]]:
    values = {
        "Doc ID": spec.doc_id,
        "Title": spec.title,
        "Family": spec.family,
        "Version": spec.version,
        "Status": spec.status,
        "Effective from": spec.effective_from,
        "Effective to": spec.effective_to,
        "Owner": spec.owner,
        "Review due": spec.review_due,
        "Supersedes": ", ".join(spec.supersedes),
        "Superseded by": ", ".join(spec.superseded_by),
        "Access groups": ", ".join(spec.acl),
    }
    return [(k, values[k]) for k in CONTROL_KEYS]


def slug(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s[:48].strip("-")


def file_name(spec: DocSpec) -> str:
    return f"{spec.doc_id}_{slug(spec.title)}.{spec.fmt}"


def closing_paragraph(spec: DocSpec) -> str:
    h = int(hashlib.sha1(f"{CORPUS_SEED}:{spec.doc_id}:handling".encode()).hexdigest(), 16)
    return (
        f"Archive ref: {canary_for(spec.doc_id)}. {HANDLING_SENTENCES[h % len(HANDLING_SENTENCES)]}"
    )


@dataclass(frozen=True)
class Placed:
    """A block with its heading label, section path and PDF page (1-based) resolved."""

    block: Block
    label: str  # heading label ('2.1 Alarm thresholds') for headings, else ''
    section_path: tuple[str, ...]
    page: int


def place_blocks(spec: DocSpec) -> list[Placed]:
    counters: list[int] = []
    path: list[str] = []
    page = 1
    out: list[Placed] = []
    for b in spec.blocks:
        if isinstance(b, PageBreak):
            page += 1
            out.append(Placed(b, "", tuple(path), page))
        elif isinstance(b, Heading):
            if b.level < 1 or b.level > len(counters) + 1:
                raise ValueError(f"{spec.doc_id}: heading {b.title!r} skips a level")
            del counters[b.level :]
            if len(counters) < b.level:
                counters.append(0)
            counters[b.level - 1] += 1
            label = ".".join(str(c) for c in counters) + " " + b.title
            del path[b.level - 1 :]
            path.append(label)
            out.append(Placed(b, label, tuple(path), page))
        else:
            out.append(Placed(b, "", tuple(path), page))
    return out


def block_facts(b: Block) -> tuple[Fact, ...]:
    if isinstance(b, Para | Bullets):
        return b.facts
    return ()


def block_text(b: Block) -> str:
    if isinstance(b, Para | HiddenPara):
        return b.text
    if isinstance(b, Bullets):
        return "\n".join(b.items)
    return ""


def _check_line(spec: DocSpec, what: str, text: str, outer_space: bool = False) -> None:
    if not text.strip() or "\n" in text or (not outer_space and text != text.strip()):
        raise ValueError(f"{spec.doc_id}: {what} must be one non-empty line, no outer spaces")


def validate_spec(spec: DocSpec) -> None:
    """Cheap checks every author gets for free."""
    for key, value in control_pairs(spec):
        if value != value.strip() or "\n" in value:
            raise ValueError(f"{spec.doc_id}: control value for {key!r} has stray whitespace")
    for p in place_blocks(spec):
        b = p.block
        if isinstance(b, Heading):
            _check_line(spec, f"heading {b.title!r}", b.title)
            if len(p.label) > MAX_HEADING_CHARS or b.title[-1] in ".,;:!?":
                raise ValueError(
                    f"{spec.doc_id}: heading {p.label!r} must be at most {MAX_HEADING_CHARS} "
                    "characters and must not end with punctuation"
                )
            if b.level > 5:
                raise ValueError(f"{spec.doc_id}: heading {p.label!r} is deeper than level 5")
        for f in block_facts(b):
            if f.sentence not in block_text(b):
                raise ValueError(f"{f.id}: sentence is not verbatim in its block")
            if not f.id.startswith("F-" + spec.doc_id.replace("-", "")):
                raise ValueError(
                    f"{f.id}: fact id must start with F-{spec.doc_id.replace('-', '')}"
                )
        texts = list(b.items) if isinstance(b, Bullets) else [block_text(b)]
        for text in texts:
            if isinstance(b, Para | HiddenPara | Bullets):
                _check_line(spec, f"a paragraph or bullet ({text[:30]!r})", text, outer_space=True)
                if text.lstrip().startswith(("#", "- ", "---")):
                    raise ValueError(
                        f"{spec.doc_id}: text starts like markup (# or - or ---): {text[:40]!r}"
                    )
            try:
                text.encode("cp1252")
            except UnicodeEncodeError as e:
                raise ValueError(f"{spec.doc_id}: character not renderable in PDF: {e}") from e
            for line in text.splitlines():
                if re.match(r"^\d+(\.\d+)*\s+\S", line):
                    raise ValueError(
                        f"{spec.doc_id}: body line starts like a heading number: {line[:40]!r}"
                    )
