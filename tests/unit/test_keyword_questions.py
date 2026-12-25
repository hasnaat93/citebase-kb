"""evals/keyword_questions.jsonl: the one-to-three word queries used for the evidence floor."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from citebase.config import KEYWORD_QUESTIONS_PATH, ROLE_GROUPS
from citebase.models.evals import Question
from corpus.content import all_docs
from corpus.spec import DECLARED_SUPERSESSIONS, DocSpec

ROOT = Path(__file__).resolve().parents[2]
FACTS = json.loads((ROOT / "corpus" / "facts.json").read_text(encoding="utf-8"))
SPECS: dict[str, DocSpec] = {d.doc_id: d for d in all_docs()}
ROWS = [
    Question.model_validate_json(line)
    for line in KEYWORD_QUESTIONS_PATH.read_text(encoding="utf-8").splitlines()
    if line
]
MAIN = [
    json.loads(line)
    for line in (ROOT / "evals" / "questions.jsonl").read_text(encoding="utf-8").splitlines()
    if line
]


def test_counts_and_splits() -> None:
    assert len(ROWS) == 36
    assert len({r.id for r in ROWS}) == 36
    assert all(r.id.startswith("q-kw-") for r in ROWS)
    assert Counter((r.split, bool(r.gold_facts)) for r in ROWS) == {
        ("dev", True): 16,
        ("dev", False): 4,
        ("test", True): 12,
        ("test", False): 4,
    }
    assert {r.role for r in ROWS} == set(ROLE_GROUPS)


def test_every_query_has_one_to_three_words_and_none_is_a_full_question() -> None:
    for r in ROWS:
        assert 1 <= len(r.question.split()) <= 3, r.id
        assert "?" not in r.question
    assert not {r.id for r in ROWS} & {m["id"] for m in MAIN}
    assert not {r.question.casefold() for r in ROWS} & {m["question"].casefold() for m in MAIN}


def test_kind_and_expectation_follow_the_gold_facts() -> None:
    for r in ROWS:
        if r.gold_facts:
            assert (r.kind, r.expect) == ("keyword", "answer"), r.id
        else:
            assert (r.kind, r.expect) == ("unanswerable", "not_in_docs"), r.id
        assert r.source == "author" and r.pair_id is None


def test_gold_facts_are_visible_to_the_asking_role_and_in_a_current_document() -> None:
    superseded = {old for old, _new in DECLARED_SUPERSESSIONS}
    for r in ROWS:
        for fact_id in r.gold_facts:
            doc_id = FACTS[fact_id]["doc_id"]
            assert ROLE_GROUPS[r.role] & set(SPECS[doc_id].acl), (r.id, doc_id)
            assert doc_id not in superseded, (r.id, doc_id)


def test_the_query_words_come_from_the_gold_fact_or_its_title() -> None:
    """A keyword row is a query a person could type to find that fact: each content word is in
    the fact sentence or in the title of its document (the nonsense rows are not checked)."""
    from citebase.retrieval.tokenize import content_words

    for r in ROWS:
        if not r.gold_facts:
            continue
        fact = FACTS[r.gold_facts[0]]
        allowed = set(content_words(fact["sentence"] + " " + SPECS[fact["doc_id"]].title))
        assert set(content_words(r.question)) <= allowed, r.id
