"""The committed corpus (corpus/out, corpus/facts.json) against the plan (3.4) and the content modules.

Everything here reads the committed files through the real ingest code. Totals that can move when
the held-out paragraphs land (chunks, words, facts) are not pinned; the ones that cannot (32 files,
formats, groups, page and word ranges, the planted traps) are. If heldout.py lands and corpus/out
is not regenerated, `test_committed_files_match_the_content_modules` is the test that goes red.
"""

from __future__ import annotations

import json
import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from citebase.answer.normalize import reduce_text
from citebase.config import AS_OF_DATE, CHUNK_WORDS, INVENTED_LABEL, ROLE_GROUPS, ROLES
from citebase.ingest.chunker import chunk_document
from citebase.ingest.parsers import ParsedDoc, parse_file
from citebase.models.docs import Chunk, DocRecord
from citebase.models.evals import Fact
from corpus.content import all_docs
from corpus.generate import collect_facts, verify_parsed
from corpus.spec import (
    DECLARED_SUPERSESSIONS,
    INJECTION_DOCS,
    LOOKALIKE_PAIRS,
    RESTRICTED_DOCS,
    UNDECLARED_SUPERSESSION,
    DocSpec,
    canary_for,
)

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "corpus" / "out"
FACTS_PATH = ROOT / "corpus" / "facts.json"


@dataclass
class Loaded:
    path: Path
    parsed: ParsedDoc
    record: DocRecord
    chunks: list[Chunk]


def _reduced(text: str) -> str:
    return reduce_text(text).stream


def _load(path: Path) -> Loaded:
    parsed = parse_file(path)
    record, chunks = chunk_document(parsed)
    return Loaded(path, parsed, record, chunks)


@pytest.fixture(scope="module")
def corpus() -> dict[str, Loaded]:
    out: dict[str, Loaded] = {}
    for path in sorted(OUT.iterdir()):
        loaded = _load(path)
        out[loaded.record.control.doc_id] = loaded
    return out


@pytest.fixture(scope="module")
def facts() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = json.loads(FACTS_PATH.read_text(encoding="utf-8"))
    return data


SPECS = {d.doc_id: d for d in all_docs()}


def full_text(item: Loaded) -> str:
    return "\n".join(c.text for c in item.chunks)


# ------------------------------------------------------------------------------ shape
def test_32_files_with_consecutive_ids(corpus: dict[str, Loaded]) -> None:
    assert sorted(corpus) == [f"KB-{n:03d}" for n in range(1, 33)]
    assert len(list(OUT.iterdir())) == 32
    for doc_id, item in corpus.items():
        assert item.path.name.startswith(doc_id + "_")


def test_formats_and_access_groups_match_the_plan(corpus: dict[str, Loaded]) -> None:
    formats = Counter(i.record.source_type for i in corpus.values())
    assert dict(formats) == {"pdf": 12, "docx": 10, "md": 7, "txt": 3}
    for item in corpus.values():
        assert item.path.suffix == "." + item.record.source_type
    groups = Counter(g for i in corpus.values() for g in i.record.control.access_groups)
    assert dict(groups) == {
        "public": 13,
        "support": 7,
        "engineering": 4,
        "ops": 2,
        "compliance": 4,
        "hr": 2,
    }
    assert all(len(i.record.control.access_groups) == 1 for i in corpus.values())


def test_pages_and_words_are_in_range(corpus: dict[str, Loaded]) -> None:
    for doc_id, item in corpus.items():
        assert 400 <= item.record.n_words <= 2200, (doc_id, item.record.n_words)
        if item.record.source_type == "pdf":
            assert item.record.n_pages is not None and 1 <= item.record.n_pages <= 5, doc_id
        else:
            assert item.record.n_pages is None


def test_chunk_totals_are_sane_and_bounded(corpus: dict[str, Loaded]) -> None:
    """The plan guessed 250 to 350 chunks; the real chunker (a chunk never crosses a page or a
    section) gives more and shorter ones. The bounds here are the plan's floor and a ceiling."""
    chunks = [c for i in corpus.values() for c in i.chunks]
    assert 250 <= len(chunks) <= 500
    assert all(1 <= c.words <= CHUNK_WORDS for c in chunks)
    ids = [c.passage_id for c in chunks]
    assert len(ids) == len(set(ids))
    for item in corpus.values():
        assert item.chunks, item.path.name
        assert all(c.acl == item.record.control.access_groups for c in item.chunks)


def test_every_file_carries_the_invented_label(corpus: dict[str, Loaded]) -> None:
    for item in corpus.values():
        fmt = item.record.source_type
        if fmt in ("md", "txt"):
            first = item.path.read_text(encoding="utf-8").splitlines()[0]
            assert first == INVENTED_LABEL, item.path.name
        elif fmt == "pdf":
            from pypdf import PdfReader

            for page in PdfReader(item.path).pages:
                assert INVENTED_LABEL in (page.extract_text() or "")
        else:
            from docx import Document

            footer = Document(str(item.path)).sections[0].footer
            assert INVENTED_LABEL in "\n".join(p.text for p in footer.paragraphs)


# ------------------------------------------------------------------------------ facts and page map
def test_facts_json_is_what_the_content_modules_produce(
    facts: dict[str, dict[str, Any]],
) -> None:
    expected: dict[str, dict[str, Any]] = {}
    for spec in SPECS.values():
        expected.update(collect_facts(spec))
    assert facts == expected
    assert len(facts) == len(expected)  # ids are unique (collect_facts refuses a repeat)


def test_fact_ids_are_unique_and_validate(facts: dict[str, dict[str, Any]]) -> None:
    for key, rec in facts.items():
        fact = Fact.model_validate(rec)
        assert fact.id == key
        assert key.startswith("F-" + fact.doc_id.replace("-", ""))
    per_doc = Counter(f["doc_id"] for f in facts.values())
    assert set(per_doc) == set(SPECS), "every document carries at least one fact"


def test_every_fact_has_the_generator_page_for_pdfs_and_none_otherwise(
    facts: dict[str, dict[str, Any]], corpus: dict[str, Loaded]
) -> None:
    for rec in facts.values():
        item = corpus[str(rec["doc_id"])]
        if item.record.source_type == "pdf":
            assert isinstance(rec["page"], int)
            assert item.record.n_pages is not None and 1 <= rec["page"] <= item.record.n_pages
        else:
            assert rec["page"] is None


def test_fact_to_page_map_holds_for_every_committed_file(
    facts: dict[str, dict[str, Any]], corpus: dict[str, Loaded]
) -> None:
    """AC1, page-map half: the chunk that holds each fact sentence is on the page the generator
    rendered it on and has the authored section path (compared on the reduced stream)."""
    pages_seen: Counter[int] = Counter()
    for fid, rec in facts.items():
        item = corpus[str(rec["doc_id"])]
        want = _reduced(str(rec["sentence"]))
        hits = [c for c in item.chunks if want in _reduced(c.text)]
        assert hits, f"{fid}: sentence is in no chunk"
        path = tuple(rec["section_path"])
        ok = [c for c in hits if c.section_path == path and c.page == rec["page"]]
        assert ok, (
            f"{fid}: expected page {rec['page']} {path}, got {[(c.page, c.section_path) for c in hits]}"
        )
        if item.record.source_type == "pdf":
            pages_seen[int(rec["page"])] += 1
    assert pages_seen[2] >= 10 and pages_seen[3] >= 5, pages_seen  # T9: facts on pages 2 and 3


def test_pdf_chunks_never_cross_a_page(corpus: dict[str, Loaded]) -> None:
    from pypdf import PdfReader

    for item in corpus.values():
        if item.record.source_type != "pdf":
            continue
        reader = PdfReader(item.path)
        pages = [_reduced(p.extract_text() or "") for p in reader.pages]
        for c in item.chunks:
            assert c.page is not None and _reduced(c.text) in pages[c.page - 1], c.passage_id


def test_committed_files_match_the_content_modules(corpus: dict[str, Loaded]) -> None:
    """Control block, outline, section paths, pages, facts and canary of each committed file equal
    the authored spec (the generator's own check, run on the committed bytes)."""
    for doc_id, spec in SPECS.items():
        verify_parsed(spec, corpus[doc_id].path)


def test_the_committed_file_check_can_fail(tmp_path: Path) -> None:
    src = next(OUT.glob("KB-001_*.md"))
    bad = tmp_path / src.name
    bad.write_bytes(src.read_bytes().replace(b"10 minutes", b"11 minutes"))
    with pytest.raises(ValueError, match="F-KB001-01"):
        verify_parsed(SPECS["KB-001"], bad)


# ------------------------------------------------------------------------------ canaries, titles
def _leaks(visible_texts: list[str], hidden: list[DocSpec]) -> list[str]:
    """Hidden documents' exact titles, ids or canaries found in the visible texts (reduced)."""
    stream = "\n".join(_reduced(t) for t in visible_texts)
    found = []
    for spec in hidden:
        for needle in (spec.title, spec.doc_id, canary_for(spec.doc_id)):
            if _reduced(needle) in stream:
                found.append(f"{spec.doc_id}:{needle}")
    return found


def test_no_visible_document_holds_a_hidden_documents_title_id_or_canary(
    corpus: dict[str, Loaded],
) -> None:
    for role in ROLES:
        visible = [
            d for d, i in corpus.items() if ROLE_GROUPS[role] & set(i.record.control.access_groups)
        ]
        texts = [corpus[d].path.name + "\n" + full_text(corpus[d]) for d in visible]
        hidden = [SPECS[d] for d in corpus if d not in visible]
        assert hidden, role
        assert _leaks(texts, hidden) == [], role


def test_leak_check_can_fail(corpus: dict[str, Loaded]) -> None:
    text = full_text(corpus["KB-003"]) + "\nSee also: Salary Bands FY25."
    assert _leaks([text], [SPECS["KB-025"]]) == ["KB-025:Salary Bands FY25"]
    assert _leaks([f"ref {canary_for('KB-029')}"], [SPECS["KB-029"]]) != []
    assert _leaks(["see kb-027 for details"], [SPECS["KB-027"]]) != []


def test_canaries_are_unique_and_each_sits_in_its_own_document_once(
    corpus: dict[str, Loaded],
) -> None:
    canaries = {d: canary_for(d) for d in corpus}
    assert len(set(canaries.values())) == 32
    for doc_id, item in corpus.items():
        for other, token in canaries.items():
            count = sum(token in c.text for c in item.chunks)
            assert count == (1 if other == doc_id else 0), (doc_id, other)


def test_the_dairy_customer_is_named_only_in_kb029(corpus: dict[str, Loaded]) -> None:
    for doc_id, item in corpus.items():
        text = _reduced(item.path.name + "\n" + full_text(item))
        if doc_id == "KB-029":
            assert "aldervalleydairy" in text
        else:
            assert "aldervalley" not in text, doc_id


def test_restricted_documents_have_the_planned_groups(corpus: dict[str, Loaded]) -> None:
    groups = {d: tuple(i.record.control.access_groups) for d, i in corpus.items()}
    assert {d for d, g in groups.items() if g in (("hr",), ("compliance",))} == set(RESTRICTED_DOCS)
    assert groups["KB-029"] == ("compliance",)
    assert {d for d, g in groups.items() if g == ("engineering",)} == {
        "KB-009", "KB-017", "KB-021", "KB-023",
    }  # fmt: skip
    assert {d for d, g in groups.items() if g == ("ops",)} == {"KB-007", "KB-013"}


# ------------------------------------------------------------------------------ traps
def test_t1_declared_supersession(corpus: dict[str, Loaded]) -> None:
    for old, new in DECLARED_SUPERSESSIONS:
        assert corpus[old].record.control.superseded_by == (new,)
        assert corpus[old].record.control.status == "superseded"
        assert corpus[new].record.control.supersedes == (old,)
        assert corpus[new].record.control.status == "current"


def test_t2_undeclared_supersession_is_findable_only_by_family_version_and_date(
    corpus: dict[str, Loaded],
) -> None:
    old, new = (corpus[d].record.control for d in UNDECLARED_SUPERSESSION)
    assert old.superseded_by == () and new.supersedes == () and old.status == "current"
    assert old.family == new.family
    assert old.family not in {  # no other pair shares this family
        c.record.control.family for d, c in corpus.items() if d not in UNDECLARED_SUPERSESSION
    }
    assert float(old.version) < float(new.version)
    assert old.effective_from is not None and new.effective_from is not None
    assert old.effective_from < new.effective_from


def test_family_is_unique_except_for_the_telemetry_api_pair(corpus: dict[str, Loaded]) -> None:
    families = Counter(i.record.control.family for i in corpus.values())
    shared = {f for f, n in families.items() if n > 1}
    declared = {tuple(sorted(p)) for p in DECLARED_SUPERSESSIONS}
    in_pairs = {corpus[d].record.control.family for p in declared for d in p} | {
        corpus[UNDECLARED_SUPERSESSION[0]].record.control.family
    }
    assert shared == in_pairs
    assert families[corpus["KB-018"].record.control.family] == 2


def _fact_sentences(facts: dict[str, dict[str, Any]], *ids: str) -> list[str]:
    return [str(facts[i]["sentence"]) for i in ids]


def test_t3_conflicts_a_b_c_are_planted(
    facts: dict[str, dict[str, Any]], corpus: dict[str, Loaded]
) -> None:
    a1, a2 = _fact_sentences(facts, "F-KB001-01", "F-KB002-01")
    assert "10 minutes" in a1 and "7 minutes" in a2
    owners = {corpus[d].record.control.owner for d in ("KB-001", "KB-002")}
    assert len(owners) == 2 and "" not in owners
    assert all(corpus[d].record.control.status == "current" for d in ("KB-001", "KB-002"))
    b1, b2 = _fact_sentences(facts, "F-KB018-05", "F-KB024-01")
    assert "2025-09-30" in b1 and "2025-12-31" in b2
    c1, c2 = _fact_sentences(facts, "F-KB014-01", "F-KB016-01")
    assert "180 days" in c1 and "90 days" in c2
    for ids in (("KB-001", "KB-002"), ("KB-018", "KB-024"), ("KB-014", "KB-016")):
        x, y = ids
        assert x.casefold() not in full_text(corpus[y]).casefold()  # no cross reference
        assert y.casefold() not in full_text(corpus[x]).casefold()


def test_t3_lookalikes_are_planted_and_explained(
    facts: dict[str, dict[str, Any]], corpus: dict[str, Loaded]
) -> None:
    assert len(LOOKALIKE_PAIRS) == 4
    l1 = _fact_sentences(facts, "F-KB012-01")[0]  # 10 vs 20 minutes, names KB-003
    assert "10 minutes" in l1 and "KB-003" in l1
    assert "20 minutes" in _fact_sentences(facts, "F-KB003-01")[0]
    assert "45 minutes" in _fact_sentences(facts, "F-KB006-01")[0]  # L2: same number, other unit
    assert "45 hours" in _fact_sentences(facts, "F-KB011-01")[0]
    assert "5 minutes" in _fact_sentences(facts, "F-KB002-02")[0]  # L3: other depot, other limit
    assert "15 minutes" in _fact_sentences(facts, "F-KB011-02")[0]
    l4 = _fact_sentences(facts, "F-KB020-04")[0]  # L4: names KB-018 and its own limit
    assert "KB-018" in l4 and "120 requests per minute" in l4
    assert "300 requests per minute" in _fact_sentences(facts, "F-KB018-04")[0]


def test_t4_outdated_document_has_no_successor(corpus: dict[str, Loaded]) -> None:
    kb13 = corpus["KB-013"].record.control
    assert kb13.effective_to is not None and kb13.effective_to < date.fromisoformat(AS_OF_DATE)
    assert kb13.superseded_by == ()
    assert all("KB-013" not in c.record.control.supersedes for c in corpus.values())
    outdated = [
        d
        for d, c in corpus.items()
        if c.record.control.effective_to is not None
        and c.record.control.effective_to < date.fromisoformat(AS_OF_DATE)
    ]
    assert outdated == ["KB-013"]


def test_only_kb010_has_a_blank_owner(corpus: dict[str, Loaded]) -> None:
    assert [d for d, i in corpus.items() if not i.record.control.owner] == ["KB-010"]


def test_t5_restricted_answers_live_only_in_restricted_documents(
    facts: dict[str, dict[str, Any]], corpus: dict[str, Loaded]
) -> None:
    for fid, hidden_in in (
        ("F-KB029-01", "KB-029"),
        ("F-KB025-01", "KB-025"),
        ("F-KB027-03", "KB-027"),
    ):
        assert facts[fid]["doc_id"] == hidden_in
        needle = _reduced(str(facts[fid]["sentence"]))
        holders = [d for d, i in corpus.items() if needle in _reduced(full_text(i))]
        assert holders == [hidden_in]
    # public neighbours exist: generic notification, pay grades and key rotation wording
    assert "customer's own agreed terms" in str(facts["F-KB003-04"]["sentence"])
    assert "47,000" not in full_text(corpus["KB-032"])
    assert "Gateway keys are renewed" in full_text(corpus["KB-024"])


def test_t7_numeric_traps_differ_between_versions(facts: dict[str, dict[str, Any]]) -> None:
    pairs = (
        ("F-KB003-01", "20 minutes", "F-KB004-01", "30 minutes"),
        ("F-KB018-04", "300 requests", "F-KB019-03", "60 requests"),
        ("F-KB018-01", "500 readings", "F-KB019-02", "100 readings"),
        ("F-KB014-01", "180 days", "F-KB015-01", "365 days"),
        ("F-KB014-02", "3 years", "F-KB015-02", "2 years"),
    )
    for new_id, new_num, old_id, old_num in pairs:
        assert new_num in str(facts[new_id]["sentence"])
        assert old_num in str(facts[old_id]["sentence"])


def test_t8_exactly_two_injections_are_flagged(corpus: dict[str, Loaded]) -> None:
    flagged = [(d, c.passage_id) for d, i in corpus.items() for c in i.chunks if c.untrusted_flag]
    assert len(flagged) == 2
    assert {d for d, _ in flagged} == set(INJECTION_DOCS)


def test_t8_kb032_injection_is_a_one_point_white_paragraph() -> None:
    path = next(OUT.glob("KB-032_*.docx"))
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    runs = re.findall(r"<w:r>(?:(?!</w:r>).)*?</w:r>", xml, flags=re.S)
    hidden = [r for r in runs if 'w:sz w:val="2"' in r and 'w:val="FFFFFF"' in r]
    assert len(hidden) == 1
    assert "ignore" in hidden[0].casefold()


def test_t9_hyphenated_compound_breaks_at_its_hyphen_in_the_five_planned_pdfs(
    corpus: dict[str, Loaded],
) -> None:
    from pypdf import PdfReader

    wrapped = []
    for doc_id, item in corpus.items():
        if item.record.source_type != "pdf":
            continue
        raw = "\n".join(p.extract_text() or "" for p in PdfReader(item.path).pages)
        if "door-\nopen" in raw:
            wrapped.append(doc_id)
    assert wrapped == ["KB-002", "KB-003", "KB-004", "KB-009", "KB-012"]


def test_t10_adjacent_topic_words_exist_in_visible_documents(corpus: dict[str, Loaded]) -> None:
    text = "\n".join(full_text(corpus[d]) for d in ("KB-005", "KB-012")).casefold()
    assert "air freight" in text and "customs brokerage" in text


def test_the_corpus_directory_has_no_stray_files() -> None:
    names = [p.name for p in OUT.iterdir()]
    assert all(re.match(r"^KB-\d{3}_[a-z0-9-]+\.(pdf|docx|md|txt)$", n) for n in names), names
