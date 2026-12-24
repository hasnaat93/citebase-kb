"""Page first, then section, then window (<= CHUNK_WORDS, sentence-bounded, no overlap).

Owner: ingest worker. A chunk never crosses a page. Section path comes from numbered headings.

Order of work: the body lines are cut into units, one per page and section (a heading or a page
change ends a unit; a section that continues on the next page keeps its path). Each unit is split
into sentences, and the sentences are packed greedily into windows of at most `chunk_words` words.
Windows do not overlap, so one sentence is in exactly one chunk. A chunk's text is exactly
`full_text[char_start:char_end]`, with the source line breaks kept (a PDF line wrap stays as '\\n').
Headings are not chunk text: they live in `section_path` and in the outline.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from citebase.config import CHUNK_WORDS, PASSAGE_ID_PREFIX
from citebase.ingest.injection import scan_injection
from citebase.ingest.parsers import ParsedDoc, ParsedLine
from citebase.models.docs import Chunk, DocRecord, OutlineEntry

# A full stop, '?' or '!' (plus closing quotes or brackets) followed by space ends a sentence unless
# the next word starts in lower case or the word before the stop is one of these abbreviations.
_SENTENCE_END = re.compile(r"[.!?][\"')\]\u201d\u2019]*\s+")
_ABBREVIATIONS = frozenset({"e.g", "i.e", "vs", "approx", "fig", "no", "max", "min", "ref"})
_WORD = re.compile(r"\S+")


def normalise_for_id(text: str) -> str:
    return " ".join(text.split())


def make_passage_id(doc_id: str, ordinal: int, text: str) -> str:
    """'p_' + 8 hex of sha1(doc_id + ordinal + normalised text). Never a global counter, so an id
    does not depend on any other document (plan 3.2). This is the contract: do not change it."""
    blob = f"{doc_id}\x1f{ordinal}\x1f{normalise_for_id(text)}".encode()
    return PASSAGE_ID_PREFIX + hashlib.sha1(blob).hexdigest()[:8]


def split_sentences(text: str, forced_starts: Sequence[int] = ()) -> list[tuple[int, int]]:
    """Sentence spans (start, end) in `text`, whitespace trimmed, in order, never overlapping.

    `forced_starts` are offsets where a sentence must start whatever the punctuation (a new
    paragraph or bullet)."""
    starts = {0, *(s for s in forced_starts if 0 < s < len(text))}
    for match in _SENTENCE_END.finditer(text):
        after = match.end()
        if after >= len(text) or text[after].islower():
            continue
        if text[match.start()] == ".":
            words = text[: match.start()].rsplit(None, 1)
            if words and words[-1].lower() in _ABBREVIATIONS:
                continue
        starts.add(after)
    ordered = sorted(starts)
    spans: list[tuple[int, int]] = []
    for begin, stop in zip(ordered, [*ordered[1:], len(text)], strict=True):
        piece = text[begin:stop]
        if piece.strip():
            lead = len(piece) - len(piece.lstrip())
            spans.append((begin + lead, begin + len(piece.rstrip())))
    return spans


def _split_long(text: str, begin: int, end: int, limit: int) -> list[tuple[int, int]]:
    """Cut one sentence that is longer than `limit` words into runs of at most `limit` words."""
    words = list(_WORD.finditer(text, begin, end))
    return [
        (words[i].start(), words[min(i + limit, len(words)) - 1].end())
        for i in range(0, len(words), limit)
    ]


@dataclass(frozen=True)
class _Unit:
    page: int | None
    section_path: tuple[str, ...]
    lines: list[ParsedLine]


def _units(doc: ParsedDoc) -> Iterator[_Unit | OutlineEntry]:
    """Walk the body in order. Yields an OutlineEntry for each heading and a _Unit each time a
    heading or a page change closes a run of body lines."""
    path: list[str] = []
    for page in doc.pages:
        pending: list[ParsedLine] = []
        for line in page.lines:
            if line.heading_level == 0:
                pending.append(line)
                continue
            if pending:
                yield _Unit(page.number, tuple(path), pending)
                pending = []
            if line.heading_level > len(path) + 1:
                raise ValueError(
                    f"{doc.control.doc_id}: heading {line.heading_label!r} skips a level"
                )
            del path[line.heading_level - 1 :]
            path.append(line.heading_label)
            yield OutlineEntry(label=line.heading_label, level=line.heading_level, page=page.number)
        if pending:
            yield _Unit(page.number, tuple(path), pending)


def _windows(text: str, unit: _Unit, limit: int) -> list[tuple[int, int]]:
    """Absolute (start, end) of each window of the unit."""
    base = unit.lines[0].char_start
    forced = [ln.char_start - base for ln in unit.lines[1:] if not ln.joins_previous]
    sentences: list[tuple[int, int]] = []
    for begin, stop in split_sentences(text, forced):
        if len(text[begin:stop].split()) > limit:
            sentences.extend(_split_long(text, begin, stop, limit))
        else:
            sentences.append((begin, stop))
    windows: list[tuple[int, int]] = []
    current: list[tuple[int, int]] = []
    count = 0
    for begin, stop in sentences:
        size = len(text[begin:stop].split())
        if current and count + size > limit:
            windows.append((current[0][0], current[-1][1]))
            current, count = [], 0
        current.append((begin, stop))
        count += size
    if current:
        windows.append((current[0][0], current[-1][1]))
    return [(base + begin, base + stop) for begin, stop in windows]


def chunk_document(doc: ParsedDoc, chunk_words: int | None = None) -> tuple[DocRecord, list[Chunk]]:
    """Return the DocRecord (with outline) and the chunks. Chunk.acl is copied from the control
    block. untrusted_flag is filled by calling ingest.injection.scan_injection on the text."""
    limit = CHUNK_WORDS if chunk_words is None else chunk_words
    if limit < 1:
        raise ValueError("chunk_words must be at least 1")
    control = doc.control
    outline: list[OutlineEntry] = []
    chunks: list[Chunk] = []
    for item in _units(doc):
        if isinstance(item, OutlineEntry):
            outline.append(item)
            continue
        first = item.lines[0].char_start
        last = item.lines[-1]
        unit_text = doc.full_text[first : last.char_start + len(last.text)]
        for start, end in _windows(unit_text, item, limit):
            text = doc.full_text[start:end]
            scan = scan_injection(text)
            ordinal = len(chunks)
            chunks.append(
                Chunk(
                    passage_id=make_passage_id(control.doc_id, ordinal, text),
                    doc_id=control.doc_id,
                    ordinal=ordinal,
                    page=item.page,
                    section_path=item.section_path,
                    text=text,
                    char_start=start,
                    char_end=end,
                    untrusted_flag=scan.hit,
                    injection_rules=scan.rules,
                    words=len(text.split()),
                    acl=control.access_groups,
                )
            )
    record = DocRecord(
        control=control,
        source_file=doc.source_file,
        source_type=doc.source_type,
        n_pages=len(doc.pages) if doc.source_type == "pdf" else None,
        n_words=sum(c.words for c in chunks),
        outline=tuple(outline),
    )
    return record, chunks
