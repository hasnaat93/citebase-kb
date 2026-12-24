"""Seeded generator: renders every DocSpec into PDF, DOCX, MD or TXT (plan 3.4).

    python corpus/generate.py [--out DIR] [--only KB-001 KB-002 ...] [--no-heldout] [--facts PATH]

Defaults: --out corpus/out, facts to corpus/facts.json (when --out is elsewhere, facts go to
<out>/facts.json unless --facts is given). Needs the `build` extra (reportlab, python-docx, pypdf).
Requires `src` and the repo root on sys.path (this file adds both).

Determinism: MD and TXT are byte-stable. DOCX is byte-stable after corpus/docx_norm.py. PDF uses
reportlab invariant=1 (byte-stable on one platform). Facts use fixed text; page numbers come
from the explicit PageBreaks and are verified against the rendered PDF text with pypdf.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)


from citebase.config import INVENTED_LABEL  # noqa: E402
from corpus.content import all_docs  # noqa: E402
from corpus.docx_norm import normalise_docx  # noqa: E402
from corpus.layout import (  # noqa: E402
    block_facts,
    closing_paragraph,
    control_pairs,
    file_name,
    place_blocks,
    validate_spec,
)
from corpus.spec import Bullets, DocSpec, Heading, HiddenPara, PageBreak, Para  # noqa: E402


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
    story: list = [Paragraph(escape(spec.title), title)]
    for k, v in control_pairs(spec):
        story.append(Paragraph(escape(f"{k}: {v}"), body))
    story.append(Spacer(1, 6))
    for pl in place_blocks(spec):
        b = pl.block
        if isinstance(b, PageBreak):
            story.append(RLPageBreak())
        elif isinstance(b, Heading):
            story.append(Paragraph(escape(pl.label), h[min(b.level, 3)]))
        elif isinstance(b, Para | HiddenPara):
            story.append(Paragraph(escape(b.text), body))
        elif isinstance(b, Bullets):
            for item in b.items:
                story.append(Paragraph(escape("- " + item), body))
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


def generate(
    out_dir: Path, only: list[str] | None = None, with_heldout: bool = True
) -> dict[str, dict[str, object]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    facts: dict[str, dict[str, object]] = {}
    for spec in all_docs(with_heldout):
        if only and spec.doc_id not in only:
            continue
        validate_spec(spec)
        data = RENDERERS[spec.fmt](spec)
        if spec.fmt == "pdf":
            verify_pdf_pages(spec, data)
        (out_dir / file_name(spec)).write_bytes(data)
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
    ap.add_argument("--facts", type=Path)
    a = ap.parse_args()
    facts = generate(a.out, a.only, not a.no_heldout)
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
