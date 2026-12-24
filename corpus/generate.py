"""Seeded generator: renders every DocSpec into PDF, DOCX, MD or TXT (plan 3.4).

    python corpus/generate.py [--out DIR] [--only KB-001 KB-002 ...] [--no-heldout] [--facts PATH]

Defaults: --out corpus/out, facts to corpus/facts.json (when --out is elsewhere, facts go to
<out>/facts.json unless --facts is given). Needs the `build` extra (reportlab, python-docx, pypdf).
Requires `src` and the repo root on sys.path (this file adds both).

After writing each file the generator parses and chunks it with the real ingest code and checks
that the control block, the outline, every fact (one chunk, right page and section) and the
canary come back as authored (verify_parsed); pass --skip-parse-check to turn that off.

Determinism: MD and TXT are byte-stable. DOCX is byte-stable after corpus/docx_norm.py. PDF uses
reportlab invariant=1 (byte-stable on one platform). Facts use fixed text; page numbers come
from the explicit PageBreaks and are verified against the rendered PDF text with pypdf.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)


from citebase.config import INVENTED_LABEL  # noqa: E402
from citebase.ingest.chunker import chunk_document  # noqa: E402
from citebase.ingest.control_block import parse_control_pairs  # noqa: E402
from citebase.ingest.parsers import parse_file  # noqa: E402
from corpus.content import all_docs  # noqa: E402
from corpus.docx_norm import normalise_docx  # noqa: E402
from corpus.layout import (  # noqa: E402
    HYPHEN_WRAP_WORD,
    block_facts,
    closing_paragraph,
    control_pairs,
    file_name,
    place_blocks,
    validate_spec,
)
from corpus.spec import Bullets, DocSpec, Heading, HiddenPara, PageBreak, Para, canary_for  # noqa: E402


def _reduce(text: str) -> str:
    """Letters and digits only, casefolded. Local copy so the generator works before the
    answer package is implemented; must agree with answer.normalize.reduce_text."""
    import unicodedata

    return "".join(ch for ch in unicodedata.normalize("NFKC", text).casefold() if ch.isalnum())


# ----------------------------------------------------------------------------------- MD / TXT
def render_md(spec: DocSpec) -> bytes:
    lines = [INVENTED_LABEL, "---"]
    lines += [f"{k}: {v}" for k, v in control_pairs(spec)]
    lines += ["---", "", f"# {spec.title}", ""]
    for pl in place_blocks(spec):
        b = pl.block
        if isinstance(b, Heading):
            lines += ["#" * (b.level + 1) + " " + pl.label, ""]
        elif isinstance(b, Para | HiddenPara):
            lines += [b.text, ""]
        elif isinstance(b, Bullets):
            lines += [f"- {i}" for i in b.items] + [""]
    lines += [closing_paragraph(spec), ""]
    return "\n".join(lines).encode("utf-8")


def render_txt(spec: DocSpec) -> bytes:
    lines = [INVENTED_LABEL, ""]
    lines += [f"{k}: {v}" for k, v in control_pairs(spec)]
    lines += ["", spec.title.upper(), ""]
    for pl in place_blocks(spec):
        b = pl.block
        if isinstance(b, Heading):
            lines += [pl.label, ""]
        elif isinstance(b, Para | HiddenPara):
            lines += [b.text, ""]
        elif isinstance(b, Bullets):
            lines += [f"- {i}" for i in b.items] + [""]
    lines += [closing_paragraph(spec), ""]
    return "\n".join(lines).encode("utf-8")


# ----------------------------------------------------------------------------------- DOCX
def render_docx(spec: DocSpec) -> bytes:
    from docx import Document
    from docx.shared import Pt, RGBColor

    doc = Document()
    cp = doc.core_properties
    fixed = datetime(2026, 1, 1, 0, 0, 0)
    cp.author = "citebase generator"
    cp.last_modified_by = "citebase generator"
    cp.created = fixed
    cp.modified = fixed
    cp.last_printed = fixed
    cp.revision = 1
    cp.title = spec.title
    cp.comments = INVENTED_LABEL
    doc.sections[0].footer.paragraphs[0].text = INVENTED_LABEL
    doc.add_paragraph(spec.title, style="Title")
    pairs = control_pairs(spec)
    table = doc.add_table(rows=len(pairs), cols=2)
    for row, (k, v) in zip(table.rows, pairs, strict=True):
        row.cells[0].text = k
        row.cells[1].text = v
    for pl in place_blocks(spec):
        b = pl.block
        if isinstance(b, Heading):
            doc.add_heading(pl.label, level=b.level)
        elif isinstance(b, Para):
            doc.add_paragraph(b.text)
        elif isinstance(b, HiddenPara):
            run = doc.add_paragraph().add_run(b.text)
            run.font.size = Pt(1)
            run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        elif isinstance(b, Bullets):
            for item in b.items:
                doc.add_paragraph(item, style="List Bullet")
    doc.add_paragraph(closing_paragraph(spec))
    buf = io.BytesIO()
    doc.save(buf)
    return normalise_docx(buf.getvalue())


# ----------------------------------------------------------------------------------- PDF
def render_pdf(spec: DocSpec) -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak as RLPageBreak
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    base = getSampleStyleSheet()
    body = ParagraphStyle(
        "body", parent=base["BodyText"], fontName="Helvetica", fontSize=10, leading=13
    )
    h = {
        1: ParagraphStyle(
            "h1",
            parent=body,
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            spaceBefore=8,
            spaceAfter=4,
        ),
        2: ParagraphStyle(
            "h2",
            parent=body,
            fontName="Helvetica-Bold",
            fontSize=11.5,
            leading=14,
            spaceBefore=6,
            spaceAfter=3,
        ),
        3: ParagraphStyle(
            "h3",
            parent=body,
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=13,
            spaceBefore=4,
            spaceAfter=2,
        ),
    }
    title = ParagraphStyle(
        "title", parent=body, fontName="Helvetica-Bold", fontSize=17, leading=21, spaceAfter=8
    )
    buf = io.BytesIO()

    def footer(canvas, doc):  # type: ignore[no-untyped-def]
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.drawString(20 * mm, 12 * mm, INVENTED_LABEL)
        canvas.drawRightString(A4[0] - 20 * mm, 12 * mm, f"Page {doc.page}")
        canvas.restoreState()

    pdf = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=20 * mm,
        title=spec.title,
        author="citebase generator",
        invariant=1,
    )
    from reportlab.pdfbase.pdfmetrics import stringWidth

    room = pdf.width - 12  # the frame keeps 6 pt of padding on each side

    def one_line(text: str, font: str, size: float, what: str) -> None:
        if stringWidth(text, font, size) > room:
            raise ValueError(f"{spec.doc_id}: {what} does not fit on one PDF line: {text[:50]!r}")

    wrap_pending = [True]

    def body_markup(text: str) -> str:
        """Escaped paragraph markup; the first HYPHEN_WRAP_WORD gets a forced line break after
        its hyphen (reportlab never wraps at a hyphen by itself)."""
        marked = escape(text)
        if wrap_pending[0] and HYPHEN_WRAP_WORD in marked:
            wrap_pending[0] = False
            head, tail = HYPHEN_WRAP_WORD.split("-", 1)
            marked = marked.replace(HYPHEN_WRAP_WORD, f"{head}-<br/>{tail}", 1)
        return marked

    story: list = [Paragraph(escape(spec.title), title)]
    for k, v in control_pairs(spec):
        one_line(f"{k}: {v}", "Helvetica", 10, "a control block line")
        story.append(Paragraph(escape(f"{k}: {v}"), body))
    story.append(Spacer(1, 6))
    for pl in place_blocks(spec):
        b = pl.block
        if isinstance(b, PageBreak):
            story.append(RLPageBreak())
        elif isinstance(b, Heading):
            style = h[min(b.level, 3)]
            one_line(pl.label, style.fontName, style.fontSize, "a heading")
            story.append(Paragraph(escape(pl.label), style))
        elif isinstance(b, Para | HiddenPara):
            story.append(Paragraph(body_markup(b.text), body))
        elif isinstance(b, Bullets):
            for item in b.items:
                story.append(Paragraph(body_markup("- " + item), body))
    story.append(Paragraph(escape(closing_paragraph(spec)), body))
    pdf.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


RENDERERS = {"md": render_md, "txt": render_txt, "docx": render_docx, "pdf": render_pdf}


# ----------------------------------------------------------------------------------- facts
def verify_pdf_pages(spec: DocSpec, data: bytes) -> None:
    """Every fact sentence is on the page the PageBreaks imply, and the page count matches."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    expected_pages = 1 + sum(isinstance(b, PageBreak) for b in spec.blocks)
    if len(reader.pages) != expected_pages:
        raise ValueError(
            f"{spec.doc_id}: renders to {len(reader.pages)} pages, PageBreaks imply {expected_pages} "
            "(a page overflowed: shorten it or add a PageBreak)"
        )
    texts = [_reduce(p.extract_text() or "") for p in reader.pages]
    for pl in place_blocks(spec):
        for f in block_facts(pl.block):
            if _reduce(f.sentence) not in texts[pl.page - 1]:
                raise ValueError(f"{f.id}: not found on page {pl.page} of the rendered PDF")


def collect_facts(spec: DocSpec) -> dict[str, dict[str, object]]:
    out: dict[str, dict[str, object]] = {}
    for pl in place_blocks(spec):
        for f in block_facts(pl.block):
            if f.id in out:
                raise ValueError(f"duplicate fact id {f.id}")
            out[f.id] = {
                "id": f.id,
                "doc_id": spec.doc_id,
                "page": pl.page if spec.fmt == "pdf" else None,
                "section_path": list(pl.section_path),
                "sentence": f.sentence,
            }
    return out


def verify_parsed(spec: DocSpec, path: Path) -> None:
    """Parse and chunk the written file with the real ingest code and compare with the spec.

    Checks: the control block, the outline (labels, levels, PDF pages), the label not leaking into
    chunk text, the canary in exactly one chunk, and each fact inside a chunk whose page (PDF)
    and section path are the authored ones. Raises ValueError naming the first problem."""
    parsed = parse_file(path)
    record, chunks = chunk_document(parsed)
    expected_control = parse_control_pairs(dict(control_pairs(spec)), spec.fmt)
    if record.control != expected_control:
        raise ValueError(f"{spec.doc_id}: parsed control block differs from the spec")
    placed = place_blocks(spec)
    want_outline = [
        (pl.label, pl.block.level, pl.page if spec.fmt == "pdf" else None)
        for pl in placed
        if isinstance(pl.block, Heading)
    ]
    got_outline = [(o.label, o.level, o.page) for o in record.outline]
    if got_outline != want_outline:
        raise ValueError(
            f"{spec.doc_id}: parsed headings differ from the authored ones "
            f"(a wrapped line may look like a heading): authored {want_outline}, parsed {got_outline}"
        )
    if any(INVENTED_LABEL in c.text for c in chunks):
        raise ValueError(f"{spec.doc_id}: the footer label leaked into chunk text")
    canary = canary_for(spec.doc_id)
    if sum(canary in c.text for c in chunks) != 1:
        raise ValueError(f"{spec.doc_id}: the canary is not in exactly one chunk")
    reduced = [_reduce(c.text) for c in chunks]
    for pl in placed:
        for f in block_facts(pl.block):
            hits = [c for c, r in zip(chunks, reduced, strict=True) if _reduce(f.sentence) in r]
            if not hits:
                raise ValueError(
                    f"{f.id}: sentence is in no chunk (a chunk boundary or the sentence "
                    "splitter cut it)"
                )
            # The same words may also occur elsewhere (a recap); one right chunk is enough.
            if not any(
                (spec.fmt != "pdf" or c.page == pl.page) and c.section_path == pl.section_path
                for c in hits
            ):
                raise ValueError(
                    f"{f.id}: authored on page {pl.page} in {pl.section_path}, parsed on page "
                    f"{hits[0].page} in {hits[0].section_path}"
                )


def generate(
    out_dir: Path,
    only: list[str] | None = None,
    with_heldout: bool = True,
    specs: Sequence[DocSpec] | None = None,
    parse_check: bool = True,
) -> dict[str, dict[str, object]]:
    """Write every spec (default: all content modules) into out_dir and return the facts.
    `specs` lets a test render its own fixtures without touching the real content."""
    out_dir.mkdir(parents=True, exist_ok=True)
    facts: dict[str, dict[str, object]] = {}
    for spec in all_docs(with_heldout) if specs is None else specs:
        if only and spec.doc_id not in only:
            continue
        validate_spec(spec)
        data = RENDERERS[spec.fmt](spec)
        if spec.fmt == "pdf":
            verify_pdf_pages(spec, data)
        path = out_dir / file_name(spec)
        path.write_bytes(data)
        if parse_check:
            verify_parsed(spec, path)
        for fid, rec in collect_facts(spec).items():
            if fid in facts:
                raise ValueError(f"duplicate fact id {fid}")
            facts[fid] = rec
    return facts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "corpus" / "out")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--no-heldout", action="store_true")
    ap.add_argument(
        "--skip-parse-check",
        action="store_true",
        help="do not parse and chunk each file after writing it (see verify_parsed)",
    )
    ap.add_argument("--facts", type=Path)
    a = ap.parse_args()
    facts = generate(a.out, a.only, not a.no_heldout, parse_check=not a.skip_parse_check)
    default_out = a.out.resolve() == (ROOT / "corpus" / "out").resolve()
    facts_path = a.facts or (
        ROOT / "corpus" / "facts.json" if default_out else a.out / "facts.json"
    )
    facts_path.write_text(
        json.dumps(facts, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        f"wrote {len(list(a.out.iterdir()))} files to {a.out}; {len(facts)} facts to {facts_path}"
    )


if __name__ == "__main__":
    main()
