"""The retrieval measurement code (src/citebase/retrieval/evaluate.py): metrics, bootstrap,
decision rule, gold matching and the stale-hit measure, each with a case that can fail."""

from __future__ import annotations

import pytest

from citebase.config import ROLES
from citebase.index_store import read_role_index
from citebase.ingest.relations import supersession_links
from citebase.models.docs import Chunk
from citebase.retrieval import evaluate as ev
from tests.fixtures_index import fixture_docs_and_chunks, fixture_role_index


# ------------------------------------------------------------------------------ metrics
def holders(**kw: set[str]) -> dict[str, frozenset[str]]:
    return {k: frozenset(v) for k, v in kw.items()}


def test_recall_counts_a_fact_once_however_many_chunks_hold_it() -> None:
    h = holders(f1={"a", "b"}, f2={"c"})
    recall, precision, mrr = ev.score_ranking(["a", "b", "x", "y", "z"], ["f1", "f2"], h)
    assert recall == 0.5  # f1 found, f2 not
    assert precision == pytest.approx(1 / 5)  # "b" adds nothing new
    assert mrr == 1.0


def test_precision_counts_chunks_that_add_a_new_fact() -> None:
    h = holders(f1={"a"}, f2={"c"}, f3={"c"})
    recall, precision, mrr = ev.score_ranking(["x", "a", "y", "c", "z"], ["f1", "f2", "f3"], h)
    assert recall == 1.0
    assert precision == pytest.approx(2 / 5)
    assert mrr == 0.5


def test_a_fact_below_rank_five_does_not_count_for_recall_but_counts_for_mrr() -> None:
    h = holders(f1={"g"})
    ranked = ["a", "b", "c", "d", "e", "f", "g", "h"]
    recall, precision, mrr = ev.score_ranking(ranked, ["f1"], h)
    assert (recall, precision) == (0.0, 0.0)
    assert mrr == pytest.approx(1 / 7)


def test_no_gold_passage_in_the_list_scores_zero() -> None:
    assert ev.score_ranking(["a", "b"], ["f1"], holders(f1={"z"})) == (0.0, 0.0, 0.0)


# ------------------------------------------------------------------------------ bootstrap
def test_bootstrap_is_fixed_by_its_seed_and_brackets_the_mean() -> None:
    values = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0, 0.5, 1.0]
    a = ev.bootstrap_interval(values)
    b = ev.bootstrap_interval(values)
    assert a == b
    assert a.n == len(values) and a.value == pytest.approx(sum(values) / len(values), abs=1e-4)
    assert 0.0 <= a.lo <= a.value <= a.hi <= 1.0


def test_bootstrap_of_a_constant_has_no_width_and_more_questions_narrow_it() -> None:
    flat = ev.bootstrap_interval([1.0] * 5)
    assert (flat.lo, flat.value, flat.hi) == (1.0, 1.0, 1.0)
    few = ev.bootstrap_interval([1.0, 0.0] * 3)
    many = ev.bootstrap_interval([1.0, 0.0] * 30)
    assert (many.hi - many.lo) < (few.hi - few.lo)


def test_bootstrap_refuses_an_empty_cell() -> None:
    with pytest.raises(ValueError):
        ev.bootstrap_interval([])


# ------------------------------------------------------------------------------ decision rule
def _scores(**kw: float) -> dict[str, float]:
    base = dict.fromkeys(ev.SIMPLICITY_ORDER, 0.5)
    base.update(kw)
    return base


def test_a_tie_goes_to_the_simplest_method_in_the_written_order() -> None:
    chosen, reason = ev.choose_method(_scores(), _scores())
    assert chosen == "bm25" and "Tied" in reason
    assert ev.SIMPLICITY_ORDER == ("bm25", "ngram", "hybrid_ngram", "lsa", "hybrid_lsa")
    para = _scores(lsa=0.9, hybrid_ngram=0.9, hybrid_lsa=0.9)
    chosen, _ = ev.choose_method(_scores(), para)
    assert chosen == "hybrid_ngram"  # simpler than lsa and hybrid_lsa


def test_a_method_that_loses_more_than_two_points_overall_is_not_eligible() -> None:
    overall = _scores(bm25=0.80, lsa=0.77)  # 0.03 below
    para = _scores(lsa=0.99)
    chosen, reason = ev.choose_method(overall, para)
    assert chosen != "lsa" and "Excluded" in reason and "lsa" in reason.split("Excluded")[1]


def test_a_loss_of_exactly_two_points_is_still_eligible() -> None:
    overall = _scores(bm25=0.80, lsa=0.78)
    chosen, _ = ev.choose_method(overall, _scores(lsa=0.9))
    assert chosen == "lsa"


def test_the_best_paraphrase_recall_wins_over_simplicity() -> None:
    chosen, _ = ev.choose_method(_scores(), _scores(hybrid_lsa=0.75, ngram=0.5))
    assert chosen == "hybrid_lsa"


def test_method_specs_map_to_modes_and_vector_methods() -> None:
    assert ev.spec_for("bm25").mode == "bm25"
    assert (ev.spec_for("ngram").vector, ev.spec_for("ngram").mode) == ("ngram", "vector")
    assert (ev.spec_for("lsa", 64).vector, ev.spec_for("lsa", 64).label) == ("lsa", "lsa@64")
    assert ev.spec_for("hybrid_lsa", 256).mode == "hybrid"
    assert ev.spec_for("hybrid_ngram").label == "hybrid_ngram"
    assert len(ev.all_specs()) == 3 + 6
    with pytest.raises(ValueError):
        ev.spec_for("neural")


# ------------------------------------------------------------------------------ gold matching
def _chunk_with(text: str) -> Chunk:
    docs, chunks = fixture_docs_and_chunks()
    return chunks[0].model_copy(update={"text": text})


def test_a_pdf_line_wrap_and_a_break_at_a_hyphen_do_not_hide_a_fact() -> None:
    sentence = "Alarm when the door-open state lasts more than 10 minutes."
    wrapped = "Alarm when the door-\nopen state lasts more\nthan 10 minutes."
    assert ev.stream(sentence) in ev.stream(wrapped)
    assert ev.stream(sentence) not in ev.stream("Alarm when the door-open state lasts 10 minutes.")


def test_every_gold_fact_of_every_question_is_held_by_a_chunk_of_the_asking_role() -> None:
    """On the committed indexes: no recall figure rests on a fact that cannot be found."""
    questions = ev.load_questions()
    facts = ev.load_facts()
    evals_by_role = {}
    for role in ROLES:
        index = read_role_index(role)
        evals_by_role[role] = ev.RoleEval.build(
            role, list(index.docs.values()), index.chunks, questions, facts
        )
    assert ev.unmatched_gold(evals_by_role.values()) == []
    held = {fid for r in evals_by_role.values() for fid in r.holders}
    assert len(held) >= 60


def test_unmatched_gold_reports_a_fact_nobody_holds() -> None:
    docs, chunks = fixture_docs_and_chunks()
    from citebase.models.evals import Fact, Question

    facts = {
        "F-X": Fact(
            id="F-X", doc_id="KB-001", page=None, section_path=(), sentence="Nothing says this."
        )
    }
    q = Question(
        id="q1",
        role="support",
        question="?",
        kind="single",
        gold_facts=["F-X"],
        expect="answer",
        split="dev",
        source="author",
    )
    role_eval = ev.RoleEval.build("support", docs, chunks, [q], facts)
    assert ev.unmatched_gold([role_eval]) == ["support:F-X"]


# ------------------------------------------------------------------------------ stale hits
def test_default_ranking_has_no_stale_hits_and_the_measure_can_see_them() -> None:
    from citebase.models.evals import Question

    docs, chunks = fixture_docs_and_chunks()
    index = fixture_role_index("support")
    assert any(link.old_doc == "KB-004" for link in supersession_links(list(index.docs.values())))
    role_eval = ev.RoleEval(
        "support",
        list(index.chunks),
        frozenset(link.old_doc for link in index.relations.superseded),
    )
    role_eval.streams = {c.passage_id: ev.stream(c.text) for c in index.chunks}
    # every passage of the fixture holds the first sentence of its own text as a fact
    target = next(c for c in index.chunks if c.doc_id == "KB-004")
    role_eval.holders = {"F-OLD": frozenset({target.passage_id})}
    q = Question(
        id="q-old",
        role="support",
        question="excursion procedure limit",
        kind="superseded",
        gold_facts=["F-OLD"],
        expect="superseded_note",
        split="dev",
        source="author",
    )
    spec = ev.spec_for("bm25")
    default = ev.evaluate_questions(index, role_eval, [q], spec)["q-old"]
    including = ev.evaluate_questions(index, role_eval, [q], spec, include_superseded=True)["q-old"]
    assert default.stale_hits == 0 and default.recall == 0.0
    assert including.stale_hits >= 1 and including.recall == 1.0
