"""One floor for every role: a role that sees more never gets "not found" where a narrower role
gets answers on the same passages, and a short query is judged like a long one.

The counts are the ones in the committed retrieval result (`floor_accuracy`, keys `monotone.*`
and `generated.*`); this file recomputes them on the committed indexes.
"""

from __future__ import annotations

import pytest

from citebase import config
from citebase.config import Role
from citebase.index_store import RoleIndex, read_role_index
from citebase.models.evals import EvalEnvelope, RetrievalReport
from citebase.retrieval import evaluate as ev
from citebase.retrieval.tokenize import content_words
from evals import run_retrieval as rr


@pytest.fixture(scope="module")
def indexes() -> dict[Role, RoleIndex]:
    return {role: read_role_index(role) for role in config.ROLES}


@pytest.fixture(scope="module")
def report() -> RetrievalReport:
    path = rr.newest_result(config.RESULTS_DIR)
    env = EvalEnvelope.model_validate_json(path.read_text(encoding="utf-8"))
    return RetrievalReport.model_validate(env.payload)


def test_nested_pairs_follow_the_group_lists() -> None:
    pairs = set(ev.nested_role_pairs())
    assert pairs == {
        ("support", "engineer"),
        ("support", "ops_manager"),
        ("support", "compliance"),
        ("engineer", "compliance"),
    }


def test_every_role_has_the_same_floor_numbers(indexes: dict[Role, RoleIndex]) -> None:
    floors = {role: index.meta.floor for role, index in indexes.items()}
    assert len({f.model_dump_json() for f in floors.values()}) == 1


def test_a_role_with_more_documents_never_gets_not_found_where_a_narrower_role_answers(
    indexes: dict[Role, RoleIndex], report: RetrievalReport
) -> None:
    """Every eval question (original and keyword) and every generated keyword query, with
    superseded documents excluded and included, for each nested pair of roles."""
    questions = ev.load_floor_questions()
    texts = list(dict.fromkeys(q.question for q in questions))
    asked = {role: texts for role in indexes}
    generated = {role: ev.generated_keyword_queries(index) for role, index in indexes.items()}
    fa = report.floor_accuracy
    for name, queries in (("questions", asked), ("generated", generated)):
        res = ev.check_monotone(indexes, queries)
        assert res.violations == [], res.violations[:5]
        assert res.pairs == 4
        assert res.narrow_answers > 500  # the check is not vacuous
        assert float(res.comparisons) == fa[f"monotone.{name}.comparisons"]
        assert float(res.narrow_answers) == fa[f"monotone.{name}.narrow_answers"]
        assert fa[f"monotone.{name}.violations"] == 0.0


def test_generated_keyword_queries_are_found_in_the_roles_own_documents(
    indexes: dict[Role, RoleIndex], report: RetrievalReport
) -> None:
    """A word or two that the role's documents hold is answered, whatever the word: the number of
    exceptions is the committed one and is small."""
    fa = report.floor_accuracy
    for role, index in indexes.items():
        queries = ev.generated_keyword_queries(index)
        singles = [q for q in queries if " " not in q]
        pairs = [q for q in queries if " " in q]
        assert len(singles) == fa[f"generated.{role}.single_n"]
        assert len(pairs) == fa[f"generated.{role}.pair_n"]
        for label, group in (("single", singles), ("pair", pairs)):
            missed = sum(ev.floor_rejects(index, q, index.meta.default_mode) for q in group)
            assert missed == fa[f"generated.{role}.{label}_not_found"]
            assert missed / len(group) < 0.02, (role, label, missed, len(group))


def test_the_one_word_door_query_is_answered_in_every_role(
    indexes: dict[Role, RoleIndex],
) -> None:
    for role, index in indexes.items():
        assert not ev.floor_rejects(index, "door", index.meta.default_mode), role


def test_words_no_role_document_holds_are_still_refused_in_every_role(
    indexes: dict[Role, RoleIndex],
) -> None:
    """Made-up tokens and out-of-corpus topics. A query is only used for a role if none of its
    words occurs in that role's documents; a query that mixes one word the role holds with words
    it does not (for example 'bitcoin price' for a role whose documents mention a price) is
    judged by the rule, not refused by it, and the result file counts those."""
    checked = 0
    for role, index in indexes.items():
        mode = index.meta.default_mode
        for query in ("zzqx", "vvkp wwjt qqzx", "pizza menu", "bitcoin", "lunch menu"):
            if any(index.bm25.has_term(w) for w in content_words(query)):
                continue
            checked += 1
            assert ev.floor_rejects(index, query, mode), (role, query)
    assert checked >= 16
