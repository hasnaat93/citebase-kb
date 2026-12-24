"""AC2: the corpus is reproducible in the sense that is actually provable (plan 3.4, AC2).

The module renders the whole corpus twice, at least 3 seconds apart, into temp folders. It is slow
(two full renders plus a sleep), so run it through the heavy wrapper, not in the quick loop.

What is compared:
  * between the two runs: MD, TXT and DOCX bytes; PDF bytes on Windows only (the committed files
    were written on Windows; byte equality of reportlab output has not been verified on Linux);
  * on every platform: extracted text, parsed control fields and chunk lists of both runs, the
    facts they return, the committed corpus/facts.json and the chunks of the committed files.
    Committed PDF and DOCX bytes are never compared, because CI renders on another platform.
If heldout.py is added and corpus/out is not regenerated, the committed-file comparisons go red.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from citebase.config import FIXED_TIMESTAMP
from citebase.ingest.chunker import chunk_document
from citebase.ingest.parsers import parse_file
from corpus.content import all_docs
from corpus.docx_norm import normalise_docx
from corpus.generate import generate, render_docx
from corpus.layout import file_name

pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "corpus" / "out"
MIN_GAP_SECONDS = 3.0


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(folder: Path) -> dict[str, dict[str, Any]]:
    """Per file: parsed text, control block, outline and the full chunk list (as plain data)."""
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(folder.iterdir()):
        if path.name == "facts.json":
            continue
        parsed = parse_file(path)
        record, chunks = chunk_document(parsed)
        out[path.name] = {
            "record": record.model_dump(mode="json"),
            "chunks": [c.model_dump(mode="json") for c in chunks],
            "text": "\n".join(c.text for c in chunks),
        }
    return out


@dataclass
class Runs:
    a: Path
    b: Path
    facts_a: dict[str, Any]
    facts_b: dict[str, Any]
    gap: float
    raw_docx_a: bytes
    raw_docx_b: bytes


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Runs:
    a = tmp_path_factory.mktemp("run_a")
    b = tmp_path_factory.mktemp("run_b")
    spec = next(d for d in all_docs() if d.fmt == "docx")
    facts_a = generate(a)
    finished_a = time.monotonic()
    raw_a = _unnormalised_docx(spec)
    time.sleep(MIN_GAP_SECONDS + 0.2)
    started_b = time.monotonic()
    raw_b = _unnormalised_docx(spec)
    facts_b = generate(b)
    return Runs(a, b, facts_a, facts_b, started_b - finished_a, raw_a, raw_b)


def _unnormalised_docx(spec: Any) -> bytes:
    """python-docx output before corpus/docx_norm.py: the control for the DOCX comparison."""
    import corpus.generate as gen

    original = gen.normalise_docx
    gen.normalise_docx = lambda data: data
    try:
        return render_docx(spec)
    finally:
        gen.normalise_docx = original


def test_the_two_runs_were_at_least_three_seconds_apart(runs: Runs) -> None:
    assert runs.gap >= MIN_GAP_SECONDS


def test_both_runs_wrote_the_same_32_files(runs: Runs) -> None:
    names_a = sorted(p.name for p in runs.a.iterdir())
    assert names_a == sorted(p.name for p in runs.b.iterdir())
    assert names_a == sorted(file_name(s) for s in all_docs())
    assert len(names_a) == 32
    assert names_a == sorted(p.name for p in OUT.iterdir())


@pytest.mark.parametrize("suffix", [".md", ".txt", ".docx"])
def test_md_txt_and_docx_bytes_are_equal_across_runs(runs: Runs, suffix: str) -> None:
    files = sorted(p.name for p in runs.a.glob(f"*{suffix}"))
    assert files
    for name in files:
        assert digest(runs.a / name) == digest(runs.b / name), name


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="PDF byte equality is only claimed on the platform that wrote the committed files "
    "(Windows); on other platforms the text, fields and chunks are compared instead",
)
def test_pdf_bytes_are_equal_across_runs_on_this_platform(runs: Runs) -> None:
    files = sorted(p.name for p in runs.a.glob("*.pdf"))
    assert len(files) == 12
    for name in files:
        assert digest(runs.a / name) == digest(runs.b / name), name


def test_docx_zip_entries_are_sorted_dated_and_compressed_the_same_way(runs: Runs) -> None:
    for path in sorted(runs.a.glob("*.docx")):
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
        assert [i.filename for i in infos] == sorted(i.filename for i in infos)
        assert all(i.date_time == FIXED_TIMESTAMP for i in infos), path.name
        assert all(i.compress_type == zipfile.ZIP_DEFLATED for i in infos)
        assert all(i.create_system == 3 and i.external_attr == 0o600 << 16 for i in infos)


def test_the_zip_rewrite_is_what_makes_docx_bytes_equal(runs: Runs) -> None:
    """Control: without the rewrite the two docx files differ, with it they are equal, so the
    byte comparison above can fail and does not pass by accident."""
    assert runs.raw_docx_a != runs.raw_docx_b, (
        "python-docx output no longer depends on the clock; the rewrite may be unnecessary"
    )
    assert normalise_docx(runs.raw_docx_a) == normalise_docx(runs.raw_docx_b)


def test_the_zip_rewrite_ignores_the_time_a_zip_was_written() -> None:
    def zipped(stamp: tuple[int, int, int, int, int, int]) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name in ("b.xml", "a.xml"):
                z.writestr(zipfile.ZipInfo(name, date_time=stamp), name * 20)
        return buf.getvalue()

    one, two = zipped((2026, 3, 1, 10, 0, 0)), zipped((2026, 3, 1, 10, 0, 6))
    assert one != two
    assert normalise_docx(one) == normalise_docx(two)


def test_extracted_text_fields_and_chunks_are_equal_across_runs(runs: Runs) -> None:
    snap_a, snap_b = snapshot(runs.a), snapshot(runs.b)
    assert snap_a == snap_b
    assert len(snap_a) == 32


def test_facts_are_equal_across_runs_and_to_the_committed_facts_file(runs: Runs) -> None:
    committed = json.loads((ROOT / "corpus" / "facts.json").read_text(encoding="utf-8"))
    assert runs.facts_a == runs.facts_b
    assert json.loads(json.dumps(runs.facts_a)) == committed


def test_regeneration_equals_the_committed_files_on_content(runs: Runs) -> None:
    """Text, control fields, outline, chunk ids, pages, offsets and text of every committed file
    equal a fresh render. PDF and DOCX bytes are not compared (platform dependent)."""
    fresh, committed = snapshot(runs.a), snapshot(OUT)
    assert sorted(fresh) == sorted(committed)
    for name in fresh:
        assert fresh[name]["record"] == committed[name]["record"], name
        assert fresh[name]["chunks"] == committed[name]["chunks"], name


def test_md_and_txt_equal_the_committed_files_after_newline_normalisation(runs: Runs) -> None:
    for path in sorted(runs.a.iterdir()):
        if path.suffix in (".md", ".txt"):
            mine = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
            theirs = (OUT / path.name).read_bytes().decode("utf-8").replace("\r\n", "\n")
            assert mine == theirs, path.name


def test_the_content_comparison_can_fail(runs: Runs, tmp_path: Path) -> None:
    """Control: change one word in a copy of a generated file and the snapshot differs."""
    src = next(runs.a.glob("KB-001_*.md"))
    copy = tmp_path / src.name
    copy.write_bytes(src.read_bytes().replace(b"10 minutes", b"11 minutes"))
    assert snapshot(tmp_path)[src.name]["chunks"] != snapshot(runs.a)[src.name]["chunks"]
