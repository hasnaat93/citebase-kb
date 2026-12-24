"""Index build over the real generated corpus (AC1 over 32 files, AC2 index half, AC11 tuning
half, AC12 scan half). Heavy: run it through the wrapper. It builds all four roles from a freshly
generated corpus (see conftest.py)."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
from pathlib import Path
from typing import cast

import numpy as np
import pytest

from citebase import config
from citebase.answer.normalize import reduce_text
from citebase.config import ROLE_GROUPS, ROLES, Role
from citebase.index_store import read_role_index
from citebase.ingest.build import (
    build_all,
    build_role_index,
    corpus_files,
    load_corpus,
)
from citebase.ingest.parsers import parse_file
from citebase.models.docs import Chunk, DocRecord
from corpus.content import all_docs
from corpus.spec import (
    DECLARED_SUPERSESSIONS,
    INJECTION_DOCS,
    LOOKALIKE_PAIRS,
    TUNING_CONFLICT_PAIRS,
    UNDECLARED_SUPERSESSION,
    canary_for,
)
from tests.integration.conftest import GeneratedCorpus

# Plan 3.4: public 13, support 7, engineering 4, ops 2, compliance 4, hr 2.
EXPECTED_DOCS: dict[Role, int] = {
    "support": 20,
    "engineer": 24,
    "ops_manager": 24,
    "compliance": 30,
}
INDEX_FILES = ("docs.json", "chunks.json", "bm25.json", "vec.npz", "relations.json", "meta.json")
PASSAGE_ID = re.compile(config.PASSAGE_ID_RE)


@pytest.fixture(scope="module")
def corpus(generated_corpus: GeneratedCorpus) -> tuple[list[DocRecord], list[Chunk]]:
    return load_corpus(generated_corpus.path)


# --------------------------------------------------------------------------- AC1: ingest, 32 files
def test_all_32_files_parse_and_every_chunk_has_its_fields(
    corpus: tuple[list[DocRecord], list[Chunk]], generated_corpus: GeneratedCorpus
) -> None:
    docs, chunks = corpus
    files = corpus_files(generated_corpus.path)
    assert len(files) == 32 and len(docs) == 32
    assert {f.suffix for f in files} == {".pdf", ".docx", ".md", ".txt"}
    by_id = {d.control.doc_id: d for d in docs}
    assert len(by_id) == 32
    assert {d.source_file for d in docs} == {f.name for f in files}
    assert {d.source_type for d in docs} == {"pdf", "docx", "md", "txt"}

    seen_ids: set[str] = set()
    ordinals: dict[str, list[int]] = {}
    for c in chunks:
        doc = by_id[c.doc_id]
        assert PASSAGE_ID.match(c.passage_id) and c.passage_id not in seen_ids
        seen_ids.add(c.passage_id)
        assert doc.control.title and doc.control.version and doc.source_type
        assert c.text.strip() and c.words == len(c.text.split()) > 0
        assert 0 <= c.char_start < c.char_end
        assert c.section_path, f"{c.doc_id} chunk {c.ordinal} has no section path"
        assert c.acl == doc.control.access_groups
        assert (c.page is not None) == (doc.source_type == "pdf")
        assert c.words <= config.CHUNK_WORDS
        ordinals.setdefault(c.doc_id, []).append(c.ordinal)
    assert set(ordinals) == set(by_id)
    for doc_id, seq in ordinals.items():
        assert seq == list(range(len(seq))), doc_id
    for doc in docs:
        assert doc.n_words == sum(c.words for c in chunks if c.doc_id == doc.control.doc_id)
        assert (doc.n_pages is not None) == (doc.source_type == "pdf")


def test_offsets_point_at_the_text_and_no_chunk_crosses_a_page(
    corpus: tuple[list[DocRecord], list[Chunk]], generated_corpus: GeneratedCorpus
) -> None:
    docs, chunks = corpus
    by_doc: dict[str, list[Chunk]] = {}
    for c in chunks:
        by_doc.setdefault(c.doc_id, []).append(c)
    crossed = 0
    for doc in docs:
        parsed = parse_file(generated_corpus.path / doc.source_file)
        spans = [
            (p.number, p.lines[0].char_start, p.lines[-1].char_start + len(p.lines[-1].text))
            for p in parsed.pages
            if p.lines
        ]
        for c in by_doc[doc.control.doc_id]:
            assert parsed.full_text[c.char_start : c.char_end] == c.text
            if doc.source_type != "pdf":
                continue
            inside = [n for n, lo, hi in spans if lo <= c.char_start and c.char_end <= hi]
            assert inside == [c.page], f"{c.doc_id} chunk {c.ordinal}: page {c.page}, {inside}"
            crossed += len(inside) != 1
    assert crossed == 0


def test_pdf_chunk_pages_and_section_paths_equal_the_authored_ones(
    corpus: tuple[list[DocRecord], list[Chunk]], generated_corpus: GeneratedCorpus
) -> None:
    docs, chunks = corpus
    kind = {d.control.doc_id: d.source_type for d in docs}
    facts = generated_corpus.facts
    assert len(facts) >= 155
    assert {str(f["doc_id"]) for f in facts.values()} == set(kind)  # every document has facts
    reduced = {id(c): reduce_text(c.text).stream for c in chunks}
    checked_pdf = 0
    for fid, fact in facts.items():
        doc_id = str(fact["doc_id"])
        needle = reduce_text(str(fact["sentence"])).stream
        hits = [c for c in chunks if c.doc_id == doc_id and needle in reduced[id(c)]]
        assert hits, f"{fid}: sentence is in no chunk"
        want_path = tuple(cast(list[str], fact["section_path"]))
        right = [c for c in hits if c.section_path == want_path]
        assert right, f"{fid}: authored in {want_path}, parsed in {[c.section_path for c in hits]}"
        if kind[doc_id] == "pdf":
            checked_pdf += 1
            assert any(c.page == fact["page"] for c in right), f"{fid}: page {fact['page']}"
        else:
            assert fact["page"] is None and all(c.page is None for c in hits)
    assert checked_pdf >= 50


def test_the_canary_of_every_document_is_in_exactly_one_chunk(
    corpus: tuple[list[DocRecord], list[Chunk]],
) -> None:
    docs, chunks = corpus
    for d in docs:
        token = canary_for(d.control.doc_id)
        assert sum(token in c.text for c in chunks if c.doc_id == d.control.doc_id) == 1
        assert not any(token in c.text for c in chunks if c.doc_id != d.control.doc_id)


# --------------------------------------------------------------------------- AC12: scan half
def test_only_the_two_planted_injections_are_flagged(
    corpus: tuple[list[DocRecord], list[Chunk]], built_indexes: Path
) -> None:
    _, chunks = corpus
    flagged = {c.doc_id for c in chunks if c.untrusted_flag}
    assert flagged == set(INJECTION_DOCS)  # both found, no clean document flagged
    for doc_id in INJECTION_DOCS:
        assert any(c.untrusted_flag and c.injection_rules for c in chunks if c.doc_id == doc_id)
    # the flag survives into the index of every role (both documents are public)
    for role in ROLES:
        index = read_role_index(role, built_indexes)
        assert {c.doc_id for c in index.chunks if c.untrusted_flag} == set(INJECTION_DOCS)


# --------------------------------------------------------------------------- per-role indexes
def test_every_role_folder_has_the_six_files_and_the_documents_of_the_acl_table(
    built_indexes: Path, corpus: tuple[list[DocRecord], list[Chunk]]
) -> None:
    docs, chunks = corpus
    spec_acl = {s.doc_id: set(s.acl) for s in all_docs()}
    assert sorted(p.name for p in built_indexes.iterdir()) == sorted(ROLES)
    for role in ROLES:
        folder = built_indexes / role
        assert sorted(p.name for p in folder.iterdir()) == sorted(INDEX_FILES)
        index = read_role_index(role, built_indexes)
        want = {doc_id for doc_id, acl in spec_acl.items() if acl & ROLE_GROUPS[role]}
        assert set(index.docs) == want
        assert len(index.docs) == EXPECTED_DOCS[role] == index.meta.n_docs
        assert index.meta.n_chunks == len(index.chunks) == len(index.vectors.passage_ids)
        assert index.meta.role == role
        assert index.chunks == sorted(
            (c for c in chunks if c.doc_id in want), key=lambda c: (c.doc_id, c.ordinal)
        )
        assert index.meta.config_hash == config.config_hash()
        assert index.meta.vector_method == config.VECTOR_METHOD
        assert len(index.meta.corpus_digest) == 40
    digests = {read_role_index(r, built_indexes).meta.corpus_digest for r in ROLES}
    assert len(digests) == 4  # four different visible file sets


def test_no_role_index_holds_a_canary_or_title_of_a_document_the_role_cannot_see(
    built_indexes: Path, corpus: tuple[list[DocRecord], list[Chunk]]
) -> None:
    docs, _ = corpus
    for role in ROLES:
        seen = {
            d.control.doc_id
            for d in docs
            if not ROLE_GROUPS[role].isdisjoint(d.control.access_groups)
        }
        blob = b"".join((built_indexes / role / name).read_bytes() for name in INDEX_FILES).decode(
            "latin-1"
        )
        for d in docs:
            if d.control.doc_id in seen:
                continue
            assert canary_for(d.control.doc_id) not in blob, (role, d.control.doc_id)
            assert d.control.title not in blob, (role, d.control.doc_id)
            assert d.source_file not in blob, (role, d.control.doc_id)


def test_relations_stay_inside_the_visible_set(built_indexes: Path) -> None:
    for role in ROLES:
        index = read_role_index(role, built_indexes)
        rel = index.relations
        passages = {c.passage_id for c in index.chunks}
        for link in rel.superseded:
            assert link.old_doc in index.docs and link.new_doc in index.docs
        for pair in rel.conflicts:
            assert {pair.a_doc, pair.b_doc} <= set(index.docs)
            assert {pair.a_passage, pair.b_passage} <= passages
            assert pair.a_doc != pair.b_doc
        assert set(rel.outdated_docs) <= set(index.docs)
        assert rel.config_hash == config.relations_config_hash()


# --------------------------------------------------------------------------- AC11, scan side
def test_supersession_declared_and_by_rule_in_every_role(built_indexes: Path) -> None:
    for role in ROLES:
        links = {
            (link.old_doc, link.new_doc): link.method
            for link in read_role_index(role, built_indexes).relations.superseded
        }
        for old, new in DECLARED_SUPERSESSIONS:
            assert links[(old, new)] == "declared", role
        assert links[UNDECLARED_SUPERSESSION] == "rule", role  # KB-015: no pointer, found by family
        assert len(links) == 3


def test_kb015_is_never_a_conflict_partner_because_it_is_superseded(built_indexes: Path) -> None:
    for role in ROLES:
        rel = read_role_index(role, built_indexes).relations
        replaced = {link.old_doc for link in rel.superseded}
        assert replaced == {"KB-004", "KB-015", "KB-019"}
        for pair in rel.conflicts:
            assert pair.a_doc not in replaced and pair.b_doc not in replaced


def test_outdated_document_is_flagged_only_where_it_is_visible(built_indexes: Path) -> None:
    for role in ROLES:
        rel = read_role_index(role, built_indexes).relations
        expected = ("KB-013",) if role in ("ops_manager", "compliance") else ()
        assert rel.outdated_docs == expected, role


def test_planted_tuning_conflicts_are_found_for_every_role(built_indexes: Path) -> None:
    planted = {
        ("KB-001", "KB-002"): {"10 min", "7 min"},
        ("KB-018", "KB-024"): {"2025-09-30", "2025-12-31"},
        ("KB-014", "KB-016"): {"180 day", "90 day"},
    }
    assert set(planted) == {tuple(sorted(p)) for p in TUNING_CONFLICT_PAIRS}
    for role in ROLES:  # KB-001/KB-002 is flagged for support, and for everyone who sees both
        rel = read_role_index(role, built_indexes).relations
        found = {(p.a_doc, p.b_doc): p for p in rel.conflicts}
        for key, values in planted.items():
            assert key in found, (role, key)
            assert any({d.a, d.b} == values for d in found[key].differing), (role, key)


def test_no_look_alike_pair_is_flagged(built_indexes: Path) -> None:
    for role in ROLES:
        rel = read_role_index(role, built_indexes).relations
        flagged = {tuple(sorted((p.a_doc, p.b_doc))) for p in rel.conflicts}
        for a, b in LOOKALIKE_PAIRS:
            assert tuple(sorted((a, b))) not in flagged, (role, a, b)


def test_the_conflict_flags_reach_search_results(built_indexes: Path) -> None:
    from citebase.models.search import principal_for
    from citebase.retrieval.search import search

    index = read_role_index("support", built_indexes)
    response = search(
        principal_for("support"), "door-open alarm after 10 minutes", index=index, k=8
    )
    assert not response.not_found
    partners: dict[str, set[str]] = {}
    for pair in index.relations.conflicts:
        partners.setdefault(pair.a_passage, set()).add(pair.b_doc)
        partners.setdefault(pair.b_passage, set()).add(pair.a_doc)
    for hit in response.hits:  # the flag is per passage: exactly the partners of that passage
        assert hit.flags.conflicts_with == tuple(sorted(partners.get(hit.passage_id, ())))
    flagged = {h.doc_id for h in response.hits if h.flags.conflicts_with}
    assert flagged & {"KB-001", "KB-002"}


# --------------------------------------------------------------------------- AC2, index half
def _same_index(a: Path, b: Path) -> None:
    for name in INDEX_FILES:
        if name == "vec.npz":
            continue
        assert (a / name).read_bytes() == (b / name).read_bytes(), name
    with np.load(a / "vec.npz") as x, np.load(b / "vec.npz") as y:
        assert sorted(x.files) == sorted(y.files)
        for key in x.files:
            assert np.array_equal(x[key], y[key]), key


def test_two_builds_are_equal(
    generated_corpus: GeneratedCorpus, built_indexes: Path, tmp_path: Path
) -> None:
    again = tmp_path / "again"
    build_all(generated_corpus.path, again)
    for role in ROLES:
        _same_index(built_indexes / role, again / role)


def test_a_role_index_does_not_depend_on_documents_the_role_cannot_see(
    generated_corpus: GeneratedCorpus, built_indexes: Path, tmp_path: Path
) -> None:
    """Delete every file the support role cannot see, rebuild, and get the same support index."""
    docs, _ = load_corpus(generated_corpus.path)
    hidden = {
        d.source_file for d in docs if ROLE_GROUPS["support"].isdisjoint(d.control.access_groups)
    }
    assert len(hidden) == 12
    smaller = tmp_path / "smaller"
    shutil.copytree(
        generated_corpus.path, smaller, ignore=lambda _d, names: [n for n in names if n in hidden]
    )
    build_all(smaller, tmp_path / "idx", ["support"])
    _same_index(built_indexes / "support", tmp_path / "idx" / "support")


def test_build_role_index_refuses_a_role_that_sees_nothing(
    corpus: tuple[list[DocRecord], list[Chunk]], tmp_path: Path
) -> None:
    docs, chunks = corpus
    hr_docs = [d for d in docs if d.control.access_groups == ("hr",)]
    hr_ids = {d.control.doc_id for d in hr_docs}
    with pytest.raises(ValueError, match="sees no passages"):
        build_role_index("support", hr_docs, [c for c in chunks if c.doc_id in hr_ids], tmp_path)


def test_the_build_script_builds_the_requested_roles(
    generated_corpus: GeneratedCorpus, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = importlib.util.spec_from_file_location(
        "build_index_script", config.ROOT / "scripts" / "build_index.py"
    )
    assert spec is not None and spec.loader is not None
    build_index = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_index)
    out = tmp_path / "idx"
    assert (
        build_index.main(
            ["--corpus", str(generated_corpus.path), "--out", str(out), "--roles", "support"]
        )
        == 0
    )
    assert [p.name for p in out.iterdir()] == ["support"]
    printed = capsys.readouterr().out
    assert re.search(
        r"support: 20 documents, \d+ passages, 3 superseded, \d+ conflict pairs", printed
    )
    with pytest.raises(SystemExit):
        build_index.main(["--corpus", str(tmp_path / "missing"), "--out", str(out)])


# --------------------------------------------------------------------------- AC11, tuning half
def test_tuning_reproduces_the_committed_thresholds(tmp_path: Path) -> None:
    """`run_relations.py --tune` on the corpus without held-out paragraphs gives the committed
    values and hash, so the later held-out content cannot have moved them."""
    from corpus.generate import generate
    from evals import run_relations

    folder = tmp_path / "pre-heldout"
    generate(folder, with_heldout=False, parse_check=False)
    result = run_relations.tune(folder)
    assert result["chosen"] == {
        "cosine_min": config.CONFLICT_COSINE_MIN,
        "min_shared_topic_terms": config.CONFLICT_MIN_SHARED_TOPIC_TERMS,
    }
    assert result["relations_config_hash"] == config.relations_config_hash()
    committed = json.loads(
        (config.ROOT / "evals" / "results" / "relations-tuning.json").read_text("utf-8")
    )
    assert committed["chosen"] == result["chosen"]
    assert committed["relations_config_hash"] == result["relations_config_hash"]
    assert committed["at_chosen"] == result["at_chosen"]
    assert committed["grid_results"] == result["grid_results"]
