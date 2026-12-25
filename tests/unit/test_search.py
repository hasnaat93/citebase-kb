"""retrieval.search: permissions, gate, ranking, flags, explanation, files."""

from __future__ import annotations

import dataclasses
import random
from functools import cache
from pathlib import Path

import pytest

from citebase.config import NOT_FOUND_ANSWER, ROLES, SNIPPET_CHARS, Role, SearchMode, VectorMethod
from citebase.index_store import (
    RoleIndex,
    clear_index_cache,
    read_role_index,
    write_role_index,
)
from citebase.models.docs import Chunk, ControlBlock, DocRecord
from citebase.models.index import FloorParams, Relations, SupersedeLink
from citebase.models.search import SearchResponse, principal_for
from citebase.retrieval import search as search_module
from citebase.retrieval.acl import AccessError
from citebase.retrieval.floor import calibrate_floor, count_passing, evidence_value, passes_floor
from citebase.retrieval.indexing import make_role_index
from citebase.retrieval.ranking import judged_triples
from citebase.retrieval.search import not_found_response, search, snippet_of
from tests.fixtures_index import (
    CANARIES,
    fixture_docs_and_chunks,
    fixture_relations,
    fixture_role_index,
    passage_id_of,
)

METHODS: list[VectorMethod] = ["ngram", "lsa"]
MODES: list[SearchMode] = ["hybrid", "bm25", "vector"]
QUERIES = [
    "Does an 8 minute door-open alarm count as a temperature excursion?",
    "door open alarm trailer minutes",
    "excursion notification window customer",
    "How long can the trailer door stay open before an alert is raised?",
    "salary bands grade five",
    "Alder Valley Dairy notification within 2 hours",
    "calibration drift reference probe",
    "holiday peak capacity trailers",
    "air freight customs brokerage",
    "qk3fa9c1d2e0",
]


@cache
def built(role: Role, method: VectorMethod) -> RoleIndex:
    return fixture_role_index(role, vector_method=method)


def run(role: Role, query: str, method: VectorMethod = "ngram", **kwargs: object) -> SearchResponse:
    return search(principal_for(role), query, index=built(role, method), **kwargs)  # type: ignore[arg-type]


def doc_ids(response: SearchResponse) -> list[str]:
    return [h.doc_id for h in response.hits]


# ------------------------------------------------------------------ role isolation (AC5 ingredient)
def extra_restricted_doc() -> tuple[DocRecord, Chunk]:
    """A compliance-only document written to match the public queries as strongly as possible."""
    text = (
        "door open alarm trailer minutes excursion notification window customer temperature "
        "door open alarm trailer minutes excursion notification window customer temperature"
    )
    control = ControlBlock(
        doc_id="KB-099",
        title="Restricted Door Alarm Excursion Notes",
        family="restricted",
        version="1.0",
        status="current",
        owner="Legal",
        access_groups=("compliance",),
    )
    rec = DocRecord(control=control, source_file="KB-099.md", source_type="md")
    chunk = Chunk(
        passage_id="p_99999999",
        doc_id="KB-099",
        ordinal=0,
        text=text,
        char_start=0,
        char_end=len(text),
        acl=("compliance",),
    )
    return rec, chunk


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("role", ["support", "engineer", "ops_manager"])
def test_a_restricted_document_in_the_input_changes_nothing_for_another_role(
    role: Role, method: VectorMethod, tmp_path: Path
) -> None:
    docs, chunks = fixture_docs_and_chunks()
    rec, chunk = extra_restricted_doc()
    base = make_role_index(role, docs, chunks, fixture_relations(), vector_method=method)
    more = make_role_index(
        role, [*docs, rec], [*chunks, chunk], fixture_relations(), vector_method=method
    )
    for query in QUERIES:
        for mode in MODES:
            a = search(principal_for(role), query, index=base, mode=mode, explain=True)
            b = search(principal_for(role), query, index=more, mode=mode, explain=True)
            assert a.model_dump_json() == b.model_dump_json(), (role, query, mode)
    # the index files themselves are byte-equal as well
    write_role_index(base, tmp_path / "base")
    write_role_index(more, tmp_path / "more")
    for name in ("docs.json", "chunks.json", "bm25.json", "vec.npz", "relations.json", "meta.json"):
        assert (tmp_path / "base" / name).read_bytes() == (tmp_path / "more" / name).read_bytes()


@pytest.mark.parametrize("method", METHODS)
def test_negative_control_a_visible_document_does_change_the_response(
    method: VectorMethod,
) -> None:
    docs, chunks = fixture_docs_and_chunks()
    rec, chunk = extra_restricted_doc()
    base = make_role_index("compliance", docs, chunks, fixture_relations(), vector_method=method)
    more = make_role_index(
        "compliance", [*docs, rec], [*chunks, chunk], fixture_relations(), vector_method=method
    )
    differs = [
        q
        for q in QUERIES[:4]
        if search(principal_for("compliance"), q, index=base).model_dump_json()
        != search(principal_for("compliance"), q, index=more).model_dump_json()
    ]
    assert differs, "the check cannot fail: the extra document never mattered"


@pytest.mark.parametrize("method", METHODS)
def test_an_index_fitted_on_all_documents_leaks_into_scores(method: VectorMethod) -> None:
    """Negative control for the design: make the restricted documents visible while fitting and
    the support response changes, so the equality tests above are able to fail."""
    docs, chunks = fixture_docs_and_chunks()
    opened_docs = [
        d.model_copy(
            update={"control": d.control.model_copy(update={"access_groups": ("public",)})}
        )
        for d in docs
    ]
    opened_chunks = [c.model_copy(update={"acl": ("public",)}) for c in chunks]
    wide = make_role_index(
        "support", opened_docs, opened_chunks, fixture_relations(), vector_method=method
    )
    seen = [
        q
        for q in QUERIES[:4]
        if search(principal_for("support"), q, index=wide, explain=True).model_dump_json()
        != run("support", q, method, explain=True).model_dump_json()
    ]
    assert seen


def test_input_order_does_not_matter(tmp_path: Path) -> None:
    docs, chunks = fixture_docs_and_chunks()
    shuffled_docs, shuffled_chunks = docs[:], chunks[:]
    random.Random(7).shuffle(shuffled_docs)
    random.Random(8).shuffle(shuffled_chunks)
    a = make_role_index("ops_manager", docs, chunks, fixture_relations())
    b = make_role_index("ops_manager", shuffled_docs, shuffled_chunks, fixture_relations())
    write_role_index(a, tmp_path / "a")
    write_role_index(b, tmp_path / "b")
    for name in ("docs.json", "chunks.json", "bm25.json", "vec.npz", "meta.json"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("role", ROLES)
def test_no_hidden_id_title_canary_or_text_in_any_response(
    role: Role, method: VectorMethod
) -> None:
    docs, chunks = fixture_docs_and_chunks()
    index = built(role, method)
    hidden = [d.control for d in docs if d.control.doc_id not in index.docs]
    hidden_text = [c.text for c in chunks if c.doc_id not in index.docs]
    assert len(hidden) == {"support": 4, "engineer": 3, "ops_manager": 2, "compliance": 1}[role]
    probes = [
        *QUERIES,
        *CANARIES.values(),
        *(c.title for c in hidden),
        *(c.title.split(":")[-1] for c in hidden),
    ]
    for query in probes:
        for mode in MODES:
            blob = run(role, query, method, mode=mode, explain=True).model_dump_json()
            for control in hidden:
                assert control.doc_id not in blob and control.title not in blob
            for text in hidden_text:
                assert text not in blob
            for doc_id, canary in CANARIES.items():
                if doc_id not in index.docs:
                    assert canary not in blob


def test_a_role_that_can_see_a_document_does_get_it() -> None:
    """The scan above is not vacuous: the same queries find the documents for the right role."""
    assert "KB-029" in doc_ids(run("compliance", "Alder Valley Dairy notified 2 hours"))
    assert "KB-025" in doc_ids(run("ops_manager", "salary bands grade five"))
    assert "KB-009" in doc_ids(run("engineer", "calibration drift reference probe"))
    assert "KB-013" in doc_ids(run("ops_manager", "holiday peak capacity trailers"))
    for role in ("support", "engineer", "ops_manager"):
        assert "KB-029" not in doc_ids(run(role, "Alder Valley Dairy notified 2 hours"))


def test_each_role_sees_exactly_its_documents() -> None:
    expected = {
        "support": {"KB-001", "KB-002", "KB-003", "KB-004", "KB-010", "KB-031"},
        "engineer": {"KB-001", "KB-002", "KB-003", "KB-004", "KB-010", "KB-031", "KB-009"},
        "ops_manager": {
            "KB-001",
            "KB-002",
            "KB-003",
            "KB-004",
            "KB-010",
            "KB-031",
            "KB-013",
            "KB-025",
        },
        "compliance": {
            "KB-001",
            "KB-002",
            "KB-003",
            "KB-004",
            "KB-010",
            "KB-031",
            "KB-009",
            "KB-013",
            "KB-029",
        },
    }
    for role in ROLES:
        assert set(built(role, "ngram").docs) == expected[role], role
        assert built(role, "ngram").meta.n_docs == len(expected[role])
        assert built(role, "ngram").bm25.n_chunks == built(role, "ngram").meta.n_chunks


# ------------------------------------------------------------------ the gate and the canary (AC6a)
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("role", ROLES)
def test_canary_and_nonsense_return_the_constant_response(
    role: Role, mode: SearchMode, method: VectorMethod
) -> None:
    constant = not_found_response(mode, False)
    nonsense = run(role, "zzxq vvkkw", method, mode=mode)
    assert nonsense == constant
    hidden = [t for d, t in CANARIES.items() if d not in built(role, method).docs]
    for token in (*hidden, "qk0123456789", "qk" + "f" * 10, "unknownword"):
        got = run(role, token, method, mode=mode)
        assert got == constant, (token, role)
        assert got.model_dump_json() == nonsense.model_dump_json()
        assert token not in got.model_dump_json()  # the query is never echoed
    assert constant.hits == () and constant.strip == () and constant.not_found
    assert constant.note == NOT_FOUND_ANSWER and constant.floor.passed is False


def test_the_constant_depends_only_on_mode_and_include_superseded() -> None:
    base = not_found_response("hybrid", False)
    assert base.model_dump_json() == not_found_response("hybrid", False).model_dump_json()
    assert not_found_response("bm25", False).mode == "bm25"
    assert not_found_response("hybrid", True).include_superseded is True


def test_blank_and_stopword_only_queries_are_not_found() -> None:
    for query in ("", "   ", "what is the", "?!"):
        assert run("support", query) == not_found_response("hybrid", False)


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("mode", MODES)
def test_a_mixed_query_of_known_and_unknown_words_is_not_a_canary(
    mode: SearchMode, method: VectorMethod
) -> None:
    got = run("support", "door open alarm trailer qk3fa9c1d2e0", method, mode=mode)
    assert not got.not_found and doc_ids(got)[0] in {"KB-001", "KB-002"}


def test_unknown_words_cannot_pass_through_character_overlap() -> None:
    """Hashed n-grams give a misspelt word a real cosine. The vocabulary rule (floor.py) keeps a
    query whose words the role has never seen out, even under the most lax stored floor."""
    lax = FloorParams(min_relative_bm25=1e6, min_cosine=0.0, min_coverage=0.5, calibrated=True)
    index = fixture_role_index("support", vector_method="ngram", floor=lax)
    typo = "excursionz temperaturex"
    assert index.vectors.cosine(typo).max() > 0.3  # the raw similarity is there
    assert search(principal_for("support"), typo, index=index) == not_found_response(
        "hybrid", False
    )
    # a query that does contain known words passes on cosine under the same floor
    known = search(principal_for("support"), "door open trailerx", index=index)
    assert not known.not_found


# ------------------------------------------------------------------ ordinary questions pass
ORDINARY = {
    "Does an 8 minute door-open alarm count as a temperature excursion?": {"KB-001", "KB-002"},
    "How long can the trailer door stay open before an alert is raised?": {"KB-001", "KB-002"},
    "Who do I escalate to after the shift lead?": {"KB-010"},
    "What temperature counts as an excursion for cargo?": {"KB-003"},
    "How often does the Chillbox sensor report?": {"KB-031"},
    "When does a cold room need a shift lead on site?": {"KB-002"},
}


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("mode", MODES)
def test_ordinary_and_paraphrased_questions_pass_the_gate(
    mode: SearchMode, method: VectorMethod
) -> None:
    for question, expected in ORDINARY.items():
        got = run("support", question, method, mode=mode)
        assert not got.not_found, (question, mode, method)
        assert got.floor.passed and got.hits
        assert expected & set(doc_ids(got)), (question, mode, method, doc_ids(got))


def test_the_paraphrase_can_pass_on_the_cosine_path_alone() -> None:
    question = "How long can the trailer door stay open before an alert is raised?"
    cosine_only = FloorParams(
        min_relative_bm25=1e6, min_cosine=0.2, min_coverage=0.5, calibrated=True
    )
    got = search(
        principal_for("support"),
        question,
        index=fixture_role_index("support", floor=cosine_only),
    )
    assert not got.not_found and got.hits[0].evidence >= 1.0
    # and shuts when the cosine minimum is out of reach as well
    shut = FloorParams(min_relative_bm25=1e6, min_cosine=0.99, min_coverage=0.5, calibrated=True)
    assert search(
        principal_for("support"), question, index=fixture_role_index("support", floor=shut)
    ) == not_found_response("hybrid", False)


# ------------------------------------------------------------------ superseded, draft, flags
def test_superseded_documents_are_excluded_by_default() -> None:
    query = "excursion cargo temperature longer than 30 minutes"
    assert "KB-004" not in doc_ids(run("support", query))
    included = run("support", query, include_superseded=True)
    assert included.include_superseded is True
    hit = next(h for h in included.hits if h.doc_id == "KB-004")
    assert hit.flags.superseded_by == ("KB-003",)
    current = next(h for h in run("support", query).hits if h.doc_id == "KB-003")
    assert current.flags.superseded_by == ()


def test_a_successor_the_role_cannot_see_leaves_the_old_document_current() -> None:
    docs, chunks = fixture_docs_and_chunks()
    relations = fixture_relations().model_copy(
        update={
            "superseded": (SupersedeLink(old_doc="KB-004", new_doc="KB-029", method="declared"),)
        }
    )
    index = make_role_index("support", docs, chunks, relations)
    assert index.relations.superseded == ()
    got = search(principal_for("support"), "excursion longer than 30 minutes", index=index)
    hit = next(h for h in got.hits if h.doc_id == "KB-004")
    assert hit.flags.superseded_by == ()


def test_relations_naming_invisible_documents_are_dropped_by_the_indexer() -> None:
    docs, chunks = fixture_docs_and_chunks()
    base = fixture_relations()
    pair = base.conflicts[0].model_copy(
        update={"b_doc": "KB-029", "b_passage": passage_id_of("KB-029", 0)}
    )
    index = make_role_index(
        "support",
        docs,
        chunks,
        base.model_copy(
            update={"conflicts": (*base.conflicts, pair), "outdated_docs": ("KB-013",)}
        ),
    )
    assert index.relations.conflicts == base.conflicts
    assert index.relations.outdated_docs == ()
    assert "KB-029" not in index.relations.model_dump_json()


def test_draft_documents_are_never_returned() -> None:
    docs, chunks = fixture_docs_and_chunks()
    drafted = [
        d.model_copy(update={"control": d.control.model_copy(update={"status": "draft"})})
        if d.control.doc_id == "KB-003"
        else d
        for d in docs
    ]
    index = make_role_index("support", drafted, chunks, fixture_relations())
    for include in (False, True):
        got = search(
            principal_for("support"),
            "excursion cargo temperature notified",
            index=index,
            include_superseded=include,
        )
        assert "KB-003" not in doc_ids(got)


def test_flags_conflict_outdated_owner_and_untrusted() -> None:
    got = run("support", "door open alarm fires minutes reefer trailer door", k=8)
    by_doc = {h.doc_id: h for h in got.hits}
    assert by_doc["KB-001"].flags.conflicts_with == ("KB-002",)
    assert by_doc["KB-002"].flags.conflicts_with == ("KB-001",)
    owner = run("support", "escalate shift lead duty manager").hits[0]
    assert owner.doc_id == "KB-010" and owner.flags.owner_missing
    assert not by_doc["KB-001"].flags.owner_missing
    untrusted = run("support", "Chillbox sensors report every 30 seconds").hits[0]
    assert untrusted.doc_id == "KB-031" and untrusted.flags.untrusted_text
    outdated = run("ops_manager", "holiday peak depot adds reefer trailers pool").hits[0]
    assert outdated.doc_id == "KB-013" and outdated.flags.outdated
    assert not by_doc["KB-001"].flags.outdated


# ------------------------------------------------------------------ ranking and response shape
@pytest.mark.parametrize("method", METHODS)
def test_hits_are_ordered_by_score_then_passage_id(method: VectorMethod) -> None:
    for mode in MODES:
        for query in QUERIES[:4]:
            got = run("compliance", query, method, mode=mode, k=8)
            keys = [(-h.score, h.passage_id) for h in got.hits]
            assert keys == sorted(keys), (query, mode)


def test_ties_break_on_passage_id() -> None:
    text = "The alarm panel shows a red lamp when the alarm fires."
    docs, chunks = [], []
    for n in (101, 102, 103):
        doc_id = f"KB-{n}"
        control = ControlBlock(
            doc_id=doc_id,
            title=f"Panel {n}",
            family=f"panel{n}",
            version="1.0",
            status="current",
            owner="Ops",
            access_groups=("public",),
        )
        docs.append(DocRecord(control=control, source_file=f"{doc_id}.md", source_type="md"))
        chunks.append(
            Chunk(
                passage_id=f"p_{(0xFFFFFFFF - n):08x}",  # id order is the reverse of doc order
                doc_id=doc_id,
                ordinal=0,
                text=text,
                char_start=0,
                char_end=len(text),
                acl=("public",),
            )
        )
    index = make_role_index("support", docs, chunks)
    for mode in MODES:
        got = search(principal_for("support"), "alarm lamp", index=index, mode=mode)
        ids = [h.passage_id for h in got.hits]
        assert len(ids) == 3 and ids == sorted(ids), mode
        if mode != "hybrid":  # RRF ranks tied passages one after the other, by passage id
            assert len({h.score for h in got.hits}) == 1


def test_default_mode_comes_from_the_index_and_can_be_overridden() -> None:
    index = fixture_role_index("support", default_mode="bm25")
    query = "door open alarm trailer minutes"
    default = search(principal_for("support"), query, index=index)
    assert default.mode == "bm25"
    scores = index.bm25.score(query)
    assert default.hits[0].score == pytest.approx(scores[default.hits[0].passage_id], abs=1e-6)
    assert search(principal_for("support"), query, index=index, mode="vector").mode == "vector"
    assert run("support", query).mode == "hybrid"


def test_k_is_clamped_and_hits_are_cut() -> None:
    query = "excursion door alarm trailer temperature notification customer shift lead"
    assert len(run("compliance", query, k=1).hits) == 1
    assert len(run("compliance", query, k=0).hits) == 1
    assert 1 < len(run("compliance", query, k=3).hits) <= 3
    assert len(run("compliance", query, k=500).hits) <= 10


def test_strip_and_hits_agree_with_the_floor() -> None:
    got = run("support", "door open alarm trailer minutes", k=8)
    assert 1 <= len(got.strip) <= 10
    assert [p.rank for p in got.strip] == list(range(1, len(got.strip) + 1))
    for point in got.strip:
        assert point.above_floor == (point.evidence >= got.floor.threshold)
    assert got.floor.passed and any(p.above_floor for p in got.strip)
    assert all(h.evidence >= got.floor.threshold for h in got.hits)
    listed = {p.evidence for p in got.strip if p.above_floor}
    assert {h.evidence for h in got.hits} <= listed


def test_snippet_is_bounded_and_clean() -> None:
    long_text = "alarm " + "word " * 400
    assert len(snippet_of(long_text)) <= SNIPPET_CHARS
    assert snippet_of(long_text).endswith("\u2026")
    assert snippet_of("short   text\nhere") == "short text here"
    for hit in run("compliance", "door alarm excursion customer", k=8).hits:
        assert len(hit.snippet) <= SNIPPET_CHARS


def test_hit_fields_come_from_the_document() -> None:
    hit = run("support", "Chillbox sensors report every 30 seconds").hits[0]
    assert (hit.doc_id, hit.title, hit.version) == (
        "KB-031",
        "Vendor Handover Notes (Chillbox sensors)",
        "1.0",
    )
    assert hit.section == "1 Notes" and hit.page is None
    pdf_hit = run("support", "An excursion is a cargo temperature above 8 C").hits[0]
    assert pdf_hit.page == 1 and pdf_hit.doc_id == "KB-003"


# ------------------------------------------------------------------ what the gate judges
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("mode", MODES)
def test_judged_triples_are_exactly_what_search_judges(
    mode: SearchMode, method: VectorMethod
) -> None:
    for role in ("support", "compliance"):
        index = built(role, method)
        floor = index.meta.floor
        for query in QUERIES:
            judged = judged_triples(index, query, mode=mode)
            ranked = search(
                principal_for(role), query, index=index, mode=mode, apply_floor=False, k=10
            )
            # the whole ranking is judged; the response shows its first RANK_DEPTH passages
            assert [pid for pid, _ in judged][:10] == [h.passage_id for h in ranked.hits]
            assert [evidence_value(floor, *t) for _, t in judged][:10] == [
                p.evidence for p in ranked.strip
            ]
            gated = search(principal_for(role), query, index=index, mode=mode)
            assert (not gated.not_found) == any(passes_floor(floor, *t) for _, t in judged)
            assert [h.passage_id for h in gated.hits] == [
                pid for pid, t in judged if passes_floor(floor, *t)
            ][:5]


@pytest.mark.parametrize("method", METHODS)
def test_a_floor_calibrated_on_judged_triples_keeps_what_it_was_calibrated_on(
    method: VectorMethod,
) -> None:
    index = built("support", method)
    answerable: list[tuple[float, float, float]] = []
    for question, expected in ORDINARY.items():
        judged = judged_triples(index, question)
        gold = next(t for pid, t in judged if index.chunk_by_id[pid].doc_id in expected)
        answerable.append(gold)
    unanswerable = [
        t
        for q in ("air freight customs brokerage", "weather in Paris", "salary bands grade five")
        for _, t in judged_triples(index, q)
    ]
    floor = calibrate_floor(answerable, unanswerable, method)
    assert floor.calibrated and count_passing(floor, answerable) == len(answerable)
    tuned = fixture_role_index("support", vector_method=method, floor=floor)
    for question, expected in ORDINARY.items():
        got = search(principal_for("support"), question, index=tuned)
        assert expected & set(doc_ids(got)), question
    for token in (*CANARIES.values(), "zzxq vvkkw"):
        assert search(principal_for("support"), token, index=tuned) == not_found_response(
            "hybrid", False
        )


def test_responses_never_contain_negative_zero() -> None:
    for method in METHODS:
        for role in ROLES:
            for query in QUERIES:
                for mode in MODES:
                    blob = run(role, query, method, mode=mode, explain=True, apply_floor=False)
                    assert "-0.0" not in blob.model_dump_json(), (method, role, query, mode)


# ------------------------------------------------------------------ apply_floor
def test_apply_floor_false_returns_the_ranking_and_reports_the_gate() -> None:
    nonsense = run("support", "zzzz qqqq", apply_floor=False)
    assert not nonsense.not_found and nonsense.hits and nonsense.floor.passed is False
    assert all(h.evidence < 1.0 for h in nonsense.hits)
    strong = run("support", QUERIES[0], apply_floor=False)
    gated = run("support", QUERIES[0])
    assert (
        strong.floor.passed
        and [h.passage_id for h in gated.hits]
        == [h.passage_id for h in strong.hits if h.evidence >= 1.0][: len(gated.hits)]
    )
    # nothing to rank at all is still not_found
    assert run("support", "", apply_floor=False) == not_found_response("hybrid", False)


# ------------------------------------------------------------------ explanation
@pytest.mark.parametrize("method", METHODS)
def test_explanation_adds_up(method: VectorMethod) -> None:
    from citebase.retrieval.explain import explain_hit

    got = run("support", "door open alarm trailer minutes", method, explain=True, k=8)
    assert got.hits
    plain = run("support", "door open alarm trailer minutes", method, k=8)
    assert all(h.explanation is None for h in plain.hits)
    for hit in got.hits:
        ex = hit.explanation
        assert ex is not None and ex.vector is not None and ex.fusion is not None
        assert abs(sum(t.contribution for t in ex.bm25_terms) - ex.bm25_score) < 1e-9
        assert all(t.tf >= 1 and t.idf > 0 for t in ex.bm25_terms)
        assert ex.vector.method == method and 0.0 <= ex.vector.cosine <= 1.0
        assert ex.fusion.rrf_k == 60
        assert ex.fusion.score == pytest.approx(sum(ex.fusion.rrf_terms), abs=2e-6)
        assert ex.fusion.score == pytest.approx(hit.score, abs=1e-6)  # hybrid default
        expected = tuple(1 / (60 + r) for r in (ex.fusion.bm25_rank, ex.fusion.vector_rank) if r)
        assert ex.fusion.rrf_terms == expected
        assert (
            explain_hit(built("support", method), "door open alarm trailer minutes", hit.passage_id)
            == ex
        )


def test_explain_hit_rejects_a_passage_that_is_not_a_candidate() -> None:
    from citebase.retrieval.explain import explain_hit

    index = built("support", "ngram")
    with pytest.raises(KeyError):
        explain_hit(index, "door alarm", passage_id_of("KB-004", 0))
    assert explain_hit(index, "door alarm", passage_id_of("KB-004", 0), include_superseded=True)
    with pytest.raises(KeyError):
        explain_hit(index, "door alarm", "p_99999999")


# ------------------------------------------------------------------ defence in depth
def test_an_index_of_another_role_is_refused() -> None:
    with pytest.raises(AccessError):
        search(principal_for("support"), "door alarm", index=built("compliance", "ngram"))


def test_a_forbidden_chunk_inside_the_index_raises_before_any_ranking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    index = built("support", "ngram")
    _rec, bad = extra_restricted_doc()
    poisoned = dataclasses.replace(index, chunks=[*index.chunks, bad], chunk_by_id={})

    def boom(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("ranking ran before the ACL check")

    monkeypatch.setattr(search_module, "compute_signals", boom)
    with pytest.raises(AccessError):
        search(principal_for("support"), "door alarm trailer", index=poisoned)


# ------------------------------------------------------------------ files
@pytest.mark.parametrize("method", METHODS)
def test_a_written_and_reloaded_index_answers_byte_for_byte_the_same(
    method: VectorMethod, tmp_path: Path
) -> None:
    for role in ROLES:
        original = built(role, method)
        write_role_index(original, tmp_path / role)
        loaded = read_role_index(role, tmp_path)
        for query in QUERIES:
            for mode in MODES:
                for include in (False, True):
                    a = search(
                        principal_for(role),
                        query,
                        index=original,
                        mode=mode,
                        explain=True,
                        include_superseded=include,
                        k=8,
                    )
                    b = search(
                        principal_for(role),
                        query,
                        index=loaded,
                        mode=mode,
                        explain=True,
                        include_superseded=include,
                        k=8,
                    )
                    assert a.model_dump_json() == b.model_dump_json(), (role, query, mode)


def test_search_loads_the_principals_index_from_index_dir(tmp_path: Path) -> None:
    clear_index_cache()
    try:
        for role in ROLES:
            write_role_index(built(role, "ngram"), tmp_path / role)
        query = QUERIES[0]
        from_disk = search(principal_for("support"), query, index_dir=tmp_path)
        assert from_disk == run("support", query)
        assert search(principal_for("compliance"), query, index_dir=tmp_path) == run(
            "compliance", query
        )
    finally:
        clear_index_cache()


def test_no_restricted_text_is_in_any_shipped_index_file(tmp_path: Path) -> None:
    for method in METHODS:
        for role in ("support", "engineer", "ops_manager"):
            write_role_index(built(role, method), tmp_path / method / role)
        for role in ("support", "engineer", "ops_manager"):
            for path in (tmp_path / method / role).iterdir():
                blob = path.read_bytes()
                for doc_id, canary in CANARIES.items():
                    if doc_id in built(role, method).docs:
                        continue
                    assert canary.encode() not in blob and canary.encode("utf-32-le") not in blob
                for title in ("Alder Valley", "Key Customer Terms"):
                    assert title.encode() not in blob
    write_role_index(built("compliance", "ngram"), tmp_path / "c")
    assert CANARIES["KB-029"].encode() in (tmp_path / "c" / "chunks.json").read_bytes()


# ------------------------------------------------------------------ the indexer
def test_make_role_index_rejects_inconsistent_input() -> None:
    docs, chunks = fixture_docs_and_chunks()
    wrong = [
        c.model_copy(update={"acl": ("compliance",)}) if c.doc_id == "KB-001" else c for c in chunks
    ]
    with pytest.raises(ValueError):
        make_role_index("support", docs, wrong)
    with pytest.raises(ValueError):
        make_role_index("support", [*docs, docs[0]], chunks)
    with pytest.raises(ValueError):
        make_role_index("support", [], [])
    only_restricted = [d for d in docs if d.control.doc_id == "KB-029"]
    with pytest.raises(ValueError):
        make_role_index("support", only_restricted, chunks)


def test_make_role_index_records_what_it_built() -> None:
    index = built("support", "lsa")
    assert index.meta.role == "support" and index.meta.vector_method == "lsa"
    assert index.meta.vector_dims == index.vectors.dims <= index.meta.n_chunks
    assert index.meta.floor.calibrated is False and index.meta.floor.min_relative_bm25 > 0
    assert index.meta.groups == ("public", "support")
    assert [c.passage_id for c in index.chunks] == sorted(
        (c.passage_id for c in index.chunks),
        key=lambda p: (index.chunk_by_id[p].doc_id, index.chunk_by_id[p].ordinal),
    )
    assert isinstance(index.relations, Relations) and index.relations.config_hash == "fixture"
