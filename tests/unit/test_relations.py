"""Relations: declared pointers, family rule, outdated, conflict candidates (plan 3.5, AC11).

Small hand-made documents; vectors are hand-made too wherever a test is about a threshold, so the
cosine is exactly what the test says. One test at the end runs the real relations vector method on
the shared fixture.
"""

from __future__ import annotations

import hashlib
from datetime import date

import numpy as np
import pytest

from citebase import config
from citebase.config import Group
from citebase.ingest.chunker import make_passage_id
from citebase.ingest.relations import (
    compute_relations,
    conflict_candidates,
    differing_values,
    fit_relation_vectors,
    outdated_documents,
    parse_version,
    supersession_links,
    topic_terms,
)
from citebase.models.docs import Chunk, ControlBlock, DocRecord, DocStatus
from citebase.models.index import Relations
from tests.fixtures_index import fixture_docs_and_chunks, passage_id_of

# The values committed by the "Fix conflict thresholds on tuning pairs" commit. If a change to the
# detector, the chunker or the tuning data moves them, this test fails on purpose: the thresholds
# were fixed before the held-out pairs were written and must not be tuned again.
PINNED_COSINE_MIN = 0.5
PINNED_MIN_SHARED = 1
PINNED_HASH = "dfe7c0a4b146"


def doc(
    doc_id: str,
    *,
    title: str | None = None,
    family: str | None = None,
    version: str = "1.0",
    status: DocStatus = "current",
    start: date | None = date(2025, 1, 1),
    end: date | None = None,
    supersedes: tuple[str, ...] = (),
    superseded_by: tuple[str, ...] = (),
) -> DocRecord:
    control = ControlBlock(
        doc_id=doc_id,
        title=title or f"Title of {doc_id}",
        family=family or f"family-{doc_id}",
        version=version,
        status=status,
        effective_from=start,
        effective_to=end,
        owner="Owner",
        supersedes=supersedes,
        superseded_by=superseded_by,
        access_groups=("public",),
    )
    return DocRecord(control=control, source_file=f"{doc_id}.md", source_type="md")


def chunk(doc_id: str, text: str, ordinal: int = 0, acl: tuple[Group, ...] = ("public",)) -> Chunk:
    return Chunk(
        passage_id=make_passage_id(doc_id, ordinal, text),
        doc_id=doc_id,
        ordinal=ordinal,
        text=text,
        char_start=0,
        char_end=len(text),
        words=len(text.split()),
        acl=acl,
    )


def vectors_with_cosine(*cosines: float) -> np.ndarray:
    """Unit rows: row 0 is (1, 0, ...); row k has cosine cosines[k-1] to row 0 and is orthogonal
    to the other rows, so row i and row j (i, j >= 1) have cosine 0."""
    n = len(cosines) + 1
    m = np.zeros((n, n), dtype=np.float32)
    m[0, 0] = 1.0
    for k, c in enumerate(cosines, start=1):
        m[k, 0] = c
        m[k, k] = float(np.sqrt(1.0 - c * c))
    return m


ALARM_A = "The door alarm fires when a trailer door stays open for 10 minutes."
ALARM_B = "The door alarm fires when a trailer door stays open for 7 minutes."


def conflicts_of(
    docs: list[DocRecord],
    chunks: list[Chunk],
    vectors: np.ndarray,
    cosine_min: float = 0.5,
    shared: int = 1,
) -> list[tuple[str, str]]:
    rel = compute_relations(
        docs, chunks, vectors, cosine_min=cosine_min, min_shared_topic_terms=shared
    )
    return [(p.a_doc, p.b_doc) for p in rel.conflicts]


# ------------------------------------------------------------------ the pinned configuration
def test_committed_thresholds_and_hash_are_pinned() -> None:
    assert config.CONFLICT_COSINE_MIN == PINNED_COSINE_MIN
    assert config.CONFLICT_MIN_SHARED_TOPIC_TERMS == PINNED_MIN_SHARED
    assert config.RELATIONS_VECTOR_METHOD == "ngram"
    assert config.relations_config_hash() == PINNED_HASH


def test_relations_record_the_pinned_hash_for_the_configured_thresholds() -> None:
    docs = [doc("KB-001"), doc("KB-002")]
    chunks = [chunk("KB-001", ALARM_A), chunk("KB-002", ALARM_B)]
    rel = compute_relations(docs, chunks, vectors_with_cosine(0.9))
    assert rel.config_hash == PINNED_HASH
    custom = compute_relations(
        docs, chunks, vectors_with_cosine(0.9), cosine_min=0.3, min_shared_topic_terms=2
    )
    assert custom.config_hash.startswith("custom-")  # never claims the pinned hash
    assert custom.config_hash != rel.config_hash


def test_untuned_thresholds_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = [doc("KB-001"), doc("KB-002")]
    chunks = [chunk("KB-001", ALARM_A), chunk("KB-002", ALARM_B)]
    monkeypatch.setattr(config, "CONFLICT_COSINE_MIN", None)
    with pytest.raises(ValueError, match="untuned"):
        compute_relations(docs, chunks, vectors_with_cosine(0.9))
    monkeypatch.setattr(config, "CONFLICT_COSINE_MIN", 0.5)
    monkeypatch.setattr(config, "CONFLICT_MIN_SHARED_TOPIC_TERMS", None)
    with pytest.raises(ValueError, match="untuned"):
        compute_relations(docs, chunks, vectors_with_cosine(0.9))


# ------------------------------------------------------------------ (1) declared pointers
def test_pointer_on_either_side_makes_one_declared_link() -> None:
    docs = [
        doc("KB-003", supersedes=("KB-004",), family="exc", version="3.0"),
        doc("KB-004", superseded_by=("KB-003",), family="exc", version="2.0", status="superseded"),
        doc("KB-018", supersedes=("KB-019",), family="api"),
        doc("KB-019", family="api"),  # only the new document points
        doc("KB-050", superseded_by=("KB-051",), family="x"),
        doc("KB-051", family="y"),  # only the old document points
    ]
    links = {(link.old_doc, link.new_doc, link.method) for link in supersession_links(docs)}
    assert links == {
        ("KB-004", "KB-003", "declared"),
        ("KB-019", "KB-018", "declared"),
        ("KB-050", "KB-051", "declared"),
    }


def test_pointer_to_a_document_outside_the_set_is_ignored() -> None:
    docs = [doc("KB-004", superseded_by=("KB-003",), status="superseded")]  # successor not visible
    assert supersession_links(docs) == ()
    assert outdated_documents(docs, (), "2026-01-01") == ()


# ------------------------------------------------------------------ (2) family rule
def test_family_rule_marks_the_older_version_when_there_is_no_pointer() -> None:
    docs = [
        doc("KB-014", family="retention", version="2.0", start=date(2025, 3, 1)),
        doc("KB-015", family="retention", version="1.0", start=date(2022, 6, 1)),
        doc("KB-099", family="other"),
    ]
    links = supersession_links(docs)
    assert [(link.old_doc, link.new_doc, link.method) for link in links] == [
        ("KB-015", "KB-014", "rule")
    ]


def test_family_rule_is_independent_of_the_order_of_documents() -> None:
    docs = [
        doc("KB-014", family="retention", version="2.0"),
        doc("KB-015", family="retention", version="1.0"),
    ]
    assert supersession_links(docs) == supersession_links(docs[::-1])


def test_family_rule_points_at_the_newest_of_three() -> None:
    docs = [
        doc("KB-021", family="f", version="1.0", start=date(2023, 1, 1)),
        doc("KB-022", family="f", version="2.0", start=date(2024, 1, 1)),
        doc("KB-023", family="f", version="3.0", start=date(2025, 1, 1)),
    ]
    got = {(link.old_doc, link.new_doc) for link in supersession_links(docs)}
    assert got == {("KB-021", "KB-023"), ("KB-022", "KB-023")}


def test_family_rule_uses_the_date_when_the_version_is_not_a_number() -> None:
    docs = [
        doc("KB-025", family="pay", version="FY24", start=date(2024, 1, 1)),
        doc("KB-026", family="pay", version="FY25", start=date(2025, 1, 1)),
    ]
    assert [(link.old_doc, link.new_doc) for link in supersession_links(docs)] == [
        ("KB-025", "KB-026")
    ]


def test_family_rule_uses_the_version_when_the_dates_are_equal_or_missing() -> None:
    docs = [
        doc("KB-031", family="f", version="1.0", start=None),
        doc("KB-032", family="f", version="1.1", start=None),
    ]
    assert [(link.old_doc, link.new_doc) for link in supersession_links(docs)] == [
        ("KB-031", "KB-032")
    ]


def test_family_rule_does_nothing_when_version_and_date_disagree() -> None:
    docs = [
        doc("KB-031", family="f", version="2.0", start=date(2024, 1, 1)),
        doc("KB-032", family="f", version="1.0", start=date(2025, 1, 1)),
    ]
    assert supersession_links(docs) == ()


def test_family_rule_does_nothing_when_nothing_can_be_compared() -> None:
    docs = [
        doc("KB-031", family="f", version="Q2", start=None),
        doc("KB-032", family="f", version="Q3", start=None),
        doc("KB-033", family="g", version="1.0", start=date(2025, 1, 1)),
        doc("KB-034", family="g", version="1.0", start=date(2025, 1, 1)),  # equal on both
    ]
    assert supersession_links(docs) == ()


def test_a_draft_never_replaces_a_document() -> None:
    docs = [
        doc("KB-031", family="f", version="1.0"),
        doc("KB-032", family="f", version="2.0", status="draft"),
    ]
    assert supersession_links(docs) == ()


def test_a_declared_pointer_wins_over_the_family_rule() -> None:
    docs = [
        doc("KB-001", family="f", version="1.0", superseded_by=("KB-002",)),
        doc("KB-002", family="f", version="2.0"),
        doc("KB-003", family="f", version="3.0"),
    ]
    got = {(link.old_doc, link.new_doc, link.method) for link in supersession_links(docs)}
    # KB-001 keeps the author's pointer and gets no second link; KB-002 has none, so the rule applies
    assert got == {("KB-001", "KB-002", "declared"), ("KB-002", "KB-003", "rule")}


def test_parse_version() -> None:
    assert parse_version("2.1") == (2, 1)
    assert parse_version("v3") == (3,)
    assert parse_version("2024.1") == (2024, 1)
    assert parse_version("FY25") is None
    assert parse_version("Q2 2025") is None
    assert parse_version("") is None


# ------------------------------------------------------------------ (3) outdated
def test_outdated_means_expired_with_no_successor() -> None:
    docs = [
        doc("KB-013", end=date(2025, 1, 31)),
        doc("KB-040", end=date(2025, 1, 31), superseded_by=("KB-041",), status="superseded"),
        doc("KB-041"),
        doc("KB-042", end=date(2026, 1, 1)),  # ends on the as-of day: not before it
        doc("KB-043", end=date(2026, 6, 1)),
        doc("KB-044"),
    ]
    links = supersession_links(docs)
    assert outdated_documents(docs, links, "2026-01-01") == ("KB-013",)
    assert outdated_documents(docs, links, "2026-02-01") == ("KB-013", "KB-042")


def test_compute_relations_uses_the_configured_as_of_date() -> None:
    docs = [doc("KB-013", end=date(2025, 12, 31))]
    rel = compute_relations(docs, [chunk("KB-013", "Holiday plan.")], vectors_with_cosine())
    assert rel.outdated_docs == ("KB-013",)
    early = compute_relations(
        docs, [chunk("KB-013", "Holiday plan.")], vectors_with_cosine(), as_of="2025-06-01"
    )
    assert early.outdated_docs == ()


# ------------------------------------------------------------------ (4) conflict candidates
def test_cosine_threshold_decides() -> None:
    docs = [doc("KB-001"), doc("KB-002")]
    chunks = [chunk("KB-001", ALARM_A), chunk("KB-002", ALARM_B)]
    assert conflicts_of(docs, chunks, vectors_with_cosine(0.6)) == [("KB-001", "KB-002")]
    assert conflicts_of(docs, chunks, vectors_with_cosine(0.5)) == [("KB-001", "KB-002")]  # >=
    assert conflicts_of(docs, chunks, vectors_with_cosine(0.49)) == []
    assert conflicts_of(docs, chunks, vectors_with_cosine(0.49), cosine_min=0.4) != []


def test_shared_topic_terms_threshold_decides() -> None:
    docs = [doc("KB-001"), doc("KB-002")]
    chunks = [
        chunk("KB-001", "Door alarm after 10 minutes."),
        chunk("KB-002", "Door alarm after 7 minutes."),
    ]
    shared = topic_terms(chunks[0].text) & topic_terms(chunks[1].text)
    assert shared  # 'door', 'alarm' (and 'minute' as a word); digits are never counted
    assert all(not any(ch.isdigit() for ch in term) for term in shared)
    n = len(shared)
    v = vectors_with_cosine(0.9)
    assert conflicts_of(docs, chunks, v, shared=n) == [("KB-001", "KB-002")]
    assert conflicts_of(docs, chunks, v, shared=n + 1) == []


def test_only_values_with_the_same_unit_are_compared() -> None:
    docs = [doc("KB-006"), doc("KB-011")]
    v = vectors_with_cosine(0.9)
    # same number, different unit: 45 minutes against 45 hours
    chunks = [
        chunk("KB-006", "Pre-cool the trailer for 45 minutes before loading."),
        chunk("KB-011", "The backup battery lasts 45 hours before loading."),
    ]
    assert conflicts_of(docs, chunks, v) == []
    # different number, different unit: 10 minutes against 4 hours
    chunks = [
        chunk("KB-006", "Pre-cool the trailer for 10 minutes before loading."),
        chunk("KB-011", "The backup battery lasts 4 hours before loading."),
    ]
    assert conflicts_of(docs, chunks, v) == []


def test_a_value_both_texts_state_is_not_a_difference() -> None:
    docs = [doc("KB-001"), doc("KB-002")]
    v = vectors_with_cosine(0.9)
    same = [chunk("KB-001", ALARM_A), chunk("KB-002", ALARM_A.replace("door alarm", "door beep"))]
    assert conflicts_of(docs, same, v) == []
    # one side states a superset: 10 and 7 against 10 only. Each side must hold a value of its own.
    superset = [
        chunk("KB-001", "Door alarm at 10 minutes, repeated every 7 minutes."),
        chunk("KB-002", "Door alarm at 10 minutes."),
    ]
    assert conflicts_of(docs, superset, v) == []
    both_own = [
        chunk("KB-001", "Door alarm at 10 minutes, repeated every 7 minutes."),
        chunk("KB-002", "Door alarm at 10 minutes, repeated every 5 minutes."),
    ]
    assert conflicts_of(docs, both_own, v) == [("KB-001", "KB-002")]


def test_dates_and_bare_numbers_are_compared_too() -> None:
    docs = [doc("KB-018"), doc("KB-024")]
    v = vectors_with_cosine(0.9)
    dates = [
        chunk("KB-018", "Version one stops answering on 2025-09-30."),
        chunk("KB-024", "Version one stops answering on 31 December 2025."),
    ]
    rel = compute_relations(docs, dates, v, cosine_min=0.5, min_shared_topic_terms=1)
    assert [(d.a, d.b) for d in rel.conflicts[0].differing] == [("2025-09-30", "2025-12-31")]
    bare = [
        chunk("KB-018", "A failed webhook is retried 5 times."),
        chunk("KB-024", "A failed webhook is retried 3 times."),
    ]
    assert conflicts_of(docs, bare, v) == [("KB-018", "KB-024")]


def test_a_text_that_names_the_other_document_is_not_a_conflict() -> None:
    docs = [doc("KB-003", title="Temperature Excursion Procedure v3 (2025)"), doc("KB-012")]
    v = vectors_with_cosine(0.9)
    plain = [
        chunk("KB-003", "An excursion is a cargo temperature above 8 C for 15 minutes."),
        chunk("KB-012", "An excursion is a cargo temperature above 8 C for 10 minutes."),
    ]
    assert conflicts_of(docs, plain, v) == [("KB-003", "KB-012")]

    by_id = [plain[0], chunk("KB-012", plain[1].text + " This differs from KB-003 on purpose.")]
    assert conflicts_of(docs, by_id, v) == []
    # naming works from either side
    by_id_reverse = [chunk("KB-003", plain[0].text + " See KB-012 for pharma."), plain[1]]
    assert conflicts_of(docs, by_id_reverse, v) == []
    # an id that is only part of a longer one is not a mention
    other = [plain[0], chunk("KB-012", plain[1].text + " Compare KB-0031 and KB-003A.")]
    assert conflicts_of(docs, other, v) == [("KB-003", "KB-012")]
    # the full title counts, even when the PDF wrapped it over two lines
    by_title = [
        plain[0],
        chunk(
            "KB-012",
            plain[1].text + " Read Temperature Excursion\nProcedure v3 (2025) first.",
        ),
    ]
    assert conflicts_of(docs, by_title, v) == []


def test_chunks_of_one_document_are_never_a_pair() -> None:
    docs = [doc("KB-001")]
    chunks = [chunk("KB-001", ALARM_A, 0), chunk("KB-001", ALARM_B, 1)]
    assert conflicts_of(docs, chunks, vectors_with_cosine(0.9)) == []


def test_superseded_documents_are_left_out_of_the_pairs() -> None:
    docs = [
        doc("KB-014", family="retention", version="2.0"),
        doc("KB-015", family="retention", version="1.0"),  # superseded by the rule only
        doc("KB-016"),
    ]
    chunks = [
        chunk("KB-014", "Photos are kept for 180 days after delivery."),
        chunk("KB-015", "Photos are kept for 365 days after delivery."),
        chunk("KB-016", "Photos are kept for 180 days after delivery."),
    ]
    # KB-015 is far from KB-014 only by its number; without the rule it would be a conflict
    v = vectors_with_cosine(0.9, 0.9)
    assert conflicts_of(docs, chunks, v) == []
    no_rule = [d for d in docs if d.control.doc_id != "KB-014"]
    assert conflicts_of(no_rule, [chunks[1], chunks[2]], vectors_with_cosine(0.9)) == [
        ("KB-015", "KB-016")
    ]


def test_a_declared_old_document_is_left_out_too() -> None:
    docs = [
        doc("KB-004", superseded_by=("KB-003",), status="superseded"),
        doc("KB-003", supersedes=("KB-004",)),
    ]
    chunks = [
        chunk("KB-004", "An excursion is a cargo temperature above 8 C for 30 minutes."),
        chunk("KB-003", "An excursion is a cargo temperature above 8 C for 15 minutes."),
    ]
    assert conflicts_of(docs, chunks, vectors_with_cosine(0.95)) == []


def test_pairs_are_ordered_and_independent_of_input_order() -> None:
    docs = [doc("KB-001"), doc("KB-002"), doc("KB-005")]
    chunks = [
        chunk("KB-005", "Late trucks wait up to 20 minutes at the dock."),
        chunk("KB-001", ALARM_A),
        chunk("KB-002", ALARM_B),
    ]
    v = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.8, 0.6]], dtype=np.float32)
    rel = compute_relations(docs, chunks, v, cosine_min=0.5, min_shared_topic_terms=1)
    assert [(p.a_doc, p.b_doc) for p in rel.conflicts] == [("KB-001", "KB-002")]
    order = [2, 0, 1]
    rel2 = compute_relations(
        docs[::-1],
        [chunks[i] for i in order],
        v[order],
        cosine_min=0.5,
        min_shared_topic_terms=1,
    )
    assert rel2 == rel
    pair = rel.conflicts[0]
    assert pair.a_passage == chunks[1].passage_id and pair.b_passage == chunks[2].passage_id
    assert pair.cosine == 0.8
    assert [(d.a, d.b) for d in pair.differing] == [("10 min", "7 min")]


def test_cosine_is_rounded_to_four_digits_and_compared_rounded() -> None:
    docs = [doc("KB-001"), doc("KB-002")]
    chunks = [chunk("KB-001", ALARM_A), chunk("KB-002", ALARM_B)]
    rel = compute_relations(
        docs, chunks, vectors_with_cosine(0.499996), cosine_min=0.5, min_shared_topic_terms=1
    )
    assert [p.cosine for p in rel.conflicts] == [0.5]  # reported 0.5 and compared as 0.5


def test_vector_rows_must_match_chunks() -> None:
    docs = [doc("KB-001"), doc("KB-002")]
    chunks = [chunk("KB-001", ALARM_A), chunk("KB-002", ALARM_B)]
    with pytest.raises(ValueError, match="one row per chunk"):
        compute_relations(
            docs,
            chunks,
            np.zeros((3, 2), dtype=np.float32),
            cosine_min=0.5,
            min_shared_topic_terms=1,
        )
    with pytest.raises(ValueError, match="unknown documents"):
        compute_relations(
            docs[:1], chunks, vectors_with_cosine(0.9), cosine_min=0.5, min_shared_topic_terms=1
        )
    with pytest.raises(ValueError, match="duplicate"):
        compute_relations(
            [docs[0], docs[0]],
            chunks[:1],
            vectors_with_cosine(),
            cosine_min=0.5,
            min_shared_topic_terms=1,
        )


def test_candidates_expose_cosine_and_shared_terms_for_the_tuning_grid() -> None:
    docs = [doc("KB-001"), doc("KB-002")]
    chunks = [chunk("KB-001", ALARM_A), chunk("KB-002", ALARM_B)]
    low = conflict_candidates(docs, chunks, vectors_with_cosine(0.3), (), min_cosine=0.2)
    assert len(low) == 1 and low[0].cosine == 0.3 and low[0].shared_terms >= 3
    assert conflict_candidates(docs, chunks, vectors_with_cosine(0.3), (), min_cosine=0.4) == []
    named = [chunk("KB-001", ALARM_A), chunk("KB-002", ALARM_B + " See KB-001.")]
    v = vectors_with_cosine(0.9)
    assert conflict_candidates(docs, named, v, ()) == []
    assert len(conflict_candidates(docs, named, v, (), drop_named=False)) == 1


def test_differing_values_pairs_in_numeric_order_and_prints_units() -> None:
    a = {("10", "min"), ("2", "min"), ("300", "per_min"), ("5", "h")}
    b = {("7", "min"), ("120", "per_min"), ("5", "h"), ("9", "km")}
    out = [(d.a, d.b) for d in differing_values(a, b)]
    assert out == [("2 min", "7 min"), ("300 per min", "120 per min")]  # 10 min has no partner
    assert differing_values({("10", "min")}, {("4", "h")}) == ()
    assert differing_values({("1", "")}, {("1", "")}) == ()


# ------------------------------------------------------------------ real vectors, small fixture
def test_fixture_alarm_pair_is_found_with_the_real_relations_vectors() -> None:
    docs, chunks = fixture_docs_and_chunks()
    public = [d for d in docs if set(d.control.access_groups) & {"public", "support"}]
    ids = {d.control.doc_id for d in public}
    visible = sorted((c for c in chunks if c.doc_id in ids), key=lambda c: (c.doc_id, c.ordinal))
    vectors = fit_relation_vectors(visible)
    rel = compute_relations(public, visible, vectors)
    pairs = {(p.a_doc, p.b_doc, p.a_passage, p.b_passage) for p in rel.conflicts}
    assert ("KB-001", "KB-002", passage_id_of("KB-001", 0), passage_id_of("KB-002", 0)) in pairs
    # KB-003 and KB-004 (superseded, declared) are not a pair even though the numbers differ
    assert not any({a, b} == {"KB-003", "KB-004"} for a, b, _, _ in pairs)
    assert [(link.old_doc, link.new_doc) for link in rel.superseded] == [("KB-004", "KB-003")]
    assert rel.config_hash == PINNED_HASH


def test_fit_relation_vectors_uses_the_relations_method_not_the_search_method(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, chunks = fixture_docs_and_chunks()
    sample = chunks[:6]
    monkeypatch.setattr(config, "VECTOR_METHOD", "lsa")
    ngram = fit_relation_vectors(sample)
    assert ngram.shape == (6, config.HASH_BUCKETS)  # still the ngram matrix
    del ngram
    monkeypatch.setattr(config, "RELATIONS_VECTOR_METHOD", "lsa")
    lsa = fit_relation_vectors(sample)
    assert lsa.shape[0] == 6 and lsa.shape[1] < config.HASH_BUCKETS


def test_relations_are_deterministic_for_the_same_set() -> None:
    """Two runs over the same set give equal relations (the visible-only claim is tested in
    tests/integration/test_build.py by deleting the hidden files and rebuilding)."""
    docs, chunks = fixture_docs_and_chunks()
    keep = {"KB-001", "KB-002", "KB-003", "KB-004"}
    sub_docs = [d for d in docs if d.control.doc_id in keep]
    sub_chunks = sorted(
        (c for c in chunks if c.doc_id in keep), key=lambda c: (c.doc_id, c.ordinal)
    )
    first = compute_relations(sub_docs, sub_chunks, fit_relation_vectors(sub_chunks))
    again = compute_relations(sub_docs, sub_chunks, fit_relation_vectors(sub_chunks))
    assert first == again
    assert isinstance(first, Relations)
    digest = hashlib.sha1(first.model_dump_json().encode()).hexdigest()
    assert digest == hashlib.sha1(again.model_dump_json().encode()).hexdigest()
