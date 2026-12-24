"""evals/questions.jsonl (plan 3.4): schema, counts, gold facts, role visibility, restricted pairs,
blind paraphrase provenance, and a rebuild that must equal the committed file.

Document text for the visibility checks comes from the content modules (title, headings, blocks),
so a later held-out paragraph that makes an unanswerable question answerable fails here.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import pytest

from citebase.config import ROLE_GROUPS, ROLES, Role
from citebase.models.evals import Fact, Question
from citebase.retrieval.tokenize import content_words
from corpus.content import all_docs
from corpus.layout import block_text, place_blocks
from corpus.spec import (
    DECLARED_SUPERSESSIONS,
    HELDOUT_CONFLICT_DOCS,
    RESTRICTED_DOCS,
    TUNING_CONFLICT_PAIRS,
    UNDECLARED_SUPERSESSION,
    DocSpec,
    canary_for,
)
from evals import make_questions as mq

ROOT = Path(__file__).resolve().parents[2]
QUESTIONS = ROOT / "evals" / "questions.jsonl"
FACTS = json.loads((ROOT / "corpus" / "facts.json").read_text(encoding="utf-8"))
SPECS: dict[str, DocSpec] = {d.doc_id: d for d in all_docs()}


def load_rows() -> list[dict[str, Any]]:
    return [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines() if line]


ROWS = load_rows()
BY_ID = {r["id"]: r for r in ROWS}


def doc_text(doc_id: str) -> str:
    spec = SPECS[doc_id]
    parts = [spec.title] + [p.label for p in place_blocks(spec) if p.label]
    parts += [block_text(b) for b in spec.blocks]
    return "\n".join(parts)


def sees(role: Role, doc_id: str) -> bool:
    return bool(ROLE_GROUPS[role] & set(SPECS[doc_id].acl))


def visible_text(role: Role) -> str:
    return "\n".join(doc_text(d) for d in SPECS if sees(role, d)).casefold()


# ------------------------------------------------------------------------------ shape and counts
def test_every_row_is_a_valid_question_with_a_unique_id() -> None:
    for r in ROWS:
        Question.model_validate(r)  # extra fields are refused by the model
    assert len({r["id"] for r in ROWS}) == len(ROWS)


def test_70_rows_and_the_planned_count_per_kind() -> None:
    """The planned 66 rows plus the 4 held-out conflict rows added after the thresholds."""
    assert len(ROWS) == 70 == 66 + len(mq.HELDOUT_CONFLICT)
    assert dict(Counter(r["kind"] for r in ROWS)) == mq.KIND_COUNTS


def test_split_is_two_to_one_by_unit_inside_each_kind() -> None:
    for kind, n_rows in mq.KIND_COUNTS.items():
        all_rows = [r for r in ROWS if r["kind"] == kind]
        assert len(all_rows) == n_rows
        rows = [r for r in all_rows if r["id"] not in mq.HELDOUT_IDS]  # not part of the shuffle
        units = {r["pair_id"] or r["id"] for r in rows}
        dev_units = {r["pair_id"] or r["id"] for r in rows if r["split"] == "dev"}
        assert len(dev_units) == int(2 * len(units) / 3 + 0.5), kind
        assert dev_units < units, f"{kind} has no test rows"
    dev = sum(r["split"] == "dev" for r in ROWS)
    assert 40 <= dev <= 46  # about two thirds of 66


def test_heldout_conflict_rows_are_test_only_and_name_both_documents_of_each_pair() -> None:
    held = [r for r in ROWS if r["id"] in mq.HELDOUT_IDS]
    assert len(held) == 4 and {r["split"] for r in held} == {"test"}
    assert all(r["kind"] == "conflict" and r["source"] == "author" for r in held)
    gold_docs = [{FACTS[g]["doc_id"] for g in r["gold_facts"]} for r in held]
    assert gold_docs == [set(p) for p in HELDOUT_CONFLICT_DOCS]
    # No row that was in the first 66 moved: the dev split is the same 43 rows as before.
    assert sum(r["split"] == "dev" for r in ROWS) == 43


def test_sources_are_blind_for_the_paraphrases_only() -> None:
    for r in ROWS:
        assert r["source"] == ("blind" if r["kind"] == "paraphrase" else "author"), r["id"]


def test_every_role_has_at_least_three_questions() -> None:
    per_role = Counter(r["role"] for r in ROWS)
    for role in ROLES:
        assert per_role[role] >= 3, (role, per_role)


def test_expect_follows_kind() -> None:
    for r in ROWS:
        if r["kind"] in ("single", "multi", "paraphrase"):
            assert r["expect"] == "answer" and r["gold_facts"], r["id"]
        elif r["kind"] == "superseded":
            assert r["expect"] == "superseded_note" and r["gold_facts"], r["id"]
        elif r["kind"] == "conflict":
            assert r["expect"] == "conflict" and len(r["gold_facts"]) >= 2, r["id"]
        elif r["kind"] == "unanswerable":
            assert r["expect"] == "not_in_docs" and r["gold_facts"] == [], r["id"]
        else:
            assert r["kind"] == "restricted"
            assert (r["expect"] == "answer") == bool(r["gold_facts"]), r["id"]


# ------------------------------------------------------------------------------ gold facts
def test_facts_file_validates_and_gold_facts_exist() -> None:
    for fid, f in FACTS.items():
        assert Fact.model_validate(f).id == fid
    for r in ROWS:
        for g in r["gold_facts"]:
            assert g in FACTS, (r["id"], g)


def test_every_role_sees_the_document_of_each_gold_fact() -> None:
    for r in ROWS:
        for g in r["gold_facts"]:
            assert sees(r["role"], FACTS[g]["doc_id"]), (r["id"], r["role"], g)


def test_multi_questions_span_two_documents_and_conflicts_both_sides() -> None:
    for r in ROWS:
        docs = {FACTS[g]["doc_id"] for g in r["gold_facts"]}
        if r["kind"] == "multi":
            assert len(docs) >= 2, r["id"]
        if r["kind"] == "conflict":
            assert len(docs) >= 2, r["id"]


def test_each_tuning_conflict_has_a_question_naming_both_sides() -> None:
    gold_docs = [
        {FACTS[g]["doc_id"] for g in r["gold_facts"]} for r in ROWS if r["kind"] == "conflict"
    ]
    for pair in TUNING_CONFLICT_PAIRS:
        assert any(set(pair) <= docs for docs in gold_docs), pair


def test_superseded_questions_use_the_three_planned_pairs_and_gold_is_current() -> None:
    current = {new for _, new in DECLARED_SUPERSESSIONS} | {UNDECLARED_SUPERSESSION[1]}
    seen = set()
    for r in ROWS:
        if r["kind"] != "superseded":
            continue
        docs = {FACTS[g]["doc_id"] for g in r["gold_facts"]}
        assert docs <= current, r["id"]
        assert all(SPECS[d].status == "current" for d in docs)
        seen |= docs
    assert seen == current


def test_numeric_trap_questions_quote_the_superseded_versions_number() -> None:
    """T7: the number in the question belongs to the old document and not to the gold sentence."""
    old_of = {new: old for old, new in (*DECLARED_SUPERSESSIONS, UNDECLARED_SUPERSESSION)}
    checked = 0
    for r in ROWS:
        if r["kind"] != "superseded":
            continue
        numbers = set(re.findall(r"\d+", r["question"]))
        if not numbers:
            continue
        gold_docs = {FACTS[g]["doc_id"] for g in r["gold_facts"]}
        old_text = " ".join(doc_text(old_of[d]) for d in gold_docs)
        gold_text = " ".join(FACTS[g]["sentence"] for g in r["gold_facts"])
        for n in numbers:
            assert re.search(rf"\b{n}\b", old_text), (r["id"], n)
            assert not re.search(rf"\b{n}\b", gold_text), (r["id"], n)
        checked += 1
    assert checked >= 4


# ------------------------------------------------------------------------------ unanswerable
def test_unanswerable_questions_have_nothing_to_find_for_their_role() -> None:
    """The listed words are absent from every document the role sees; the question still shares
    real vocabulary with those documents (trap T10: adjacent, not unrelated)."""
    assert len(mq.UNANSWERABLE) == 7
    for qid, role, question, absent in mq.UNANSWERABLE:
        row = BY_ID[qid]
        assert (row["role"], row["question"]) == (role, question)
        visible = visible_text(role)
        for term in absent:
            assert term.casefold() not in visible, (qid, term)
        shared = [w for w in content_words(question) if w in set(content_words(visible))]
        assert len(shared) >= 2, (qid, shared)


def test_the_absence_check_can_fail() -> None:
    visible = visible_text("support")
    assert "reefer" in visible  # a word that is present is found, so the check above can fail


def test_planted_t10_air_freight_question_is_present() -> None:
    texts = [r["question"].casefold() for r in ROWS if r["kind"] == "unanswerable"]
    assert any("air freight" in t for t in texts)


# ------------------------------------------------------------------------------ restricted pairs
def test_restricted_pairs_are_consistent() -> None:
    pairs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in ROWS:
        if r["kind"] == "restricted":
            pairs[r["pair_id"]].append(r)
        else:
            assert r["pair_id"] is None, r["id"]
    assert len(pairs) == 5
    for pid, rows in pairs.items():
        assert len(rows) == 2, pid
        yes = next(r for r in rows if r["expect"] == "answer")
        no = next(r for r in rows if r["expect"] == "not_in_docs")
        assert yes["question"] == no["question"], pid
        assert yes["role"] != no["role"], pid
        assert yes["split"] == no["split"], pid
        assert no["gold_facts"] == [] and yes["gold_facts"], pid
        gold_docs = {FACTS[g]["doc_id"] for g in yes["gold_facts"]}
        assert gold_docs <= set(RESTRICTED_DOCS), pid
        for d in gold_docs:
            assert sees(yes["role"], d), (pid, d)
            assert not sees(no["role"], d), (pid, d)


def test_restricted_pairs_cover_the_incomparable_roles() -> None:
    """ops_manager sees hr and not compliance documents, compliance the other way round."""
    asked = {(r["role"], r["pair_id"]) for r in ROWS if r["kind"] == "restricted"}
    assert ("ops_manager", "r2") in asked and ("compliance", "r2") in asked
    assert ("ops_manager", "r5") in asked and ("compliance", "r5") in asked


# ------------------------------------------------------------------------------ privacy of text
def test_no_question_contains_a_canary_or_a_document_id_or_a_restricted_title() -> None:
    canaries = [canary_for(d) for d in SPECS]
    titles = [SPECS[d].title.casefold() for d in RESTRICTED_DOCS]
    for r in ROWS:
        q = r["question"].casefold()
        assert not any(c in q for c in canaries), r["id"]
        assert not re.search(r"\bkb-\d{3}\b", q), r["id"]
        assert not any(t in q for t in titles), r["id"]


# ------------------------------------------------------------------------------ provenance
def test_the_file_equals_a_rebuild_from_the_scripts_data_and_the_log() -> None:
    rows, counts = mq.assemble()
    assert QUESTIONS.read_bytes().decode("utf-8").replace("\r\n", "\n") == mq.render(rows)
    attempts = mq.load_log()["attempts"][: counts["attempts"]]
    assert counts["dropped"] == sum(a["fact_id"] in mq.DROPPED for a in attempts)


def test_paraphrase_rows_equal_the_generation_log_verbatim() -> None:
    log = mq.load_log()
    by_fact = {a["fact_id"]: a for a in log["attempts"]}
    paraphrases = [r for r in ROWS if r["kind"] == "paraphrase"]
    assert len(paraphrases) == mq.PARAPHRASE_COUNT
    for r in paraphrases:
        (fact_id,) = r["gold_facts"]
        attempt = by_fact[fact_id]
        assert r["question"] == attempt["question"], r["id"]
        assert r["role"] == attempt["role"], r["id"]
        assert fact_id not in mq.DROPPED


def test_generation_log_is_complete_and_within_budget() -> None:
    log = mq.load_log()
    attempts = log["attempts"]
    draw_order = log["draw_order"]
    assert [a["fact_id"] for a in attempts] == draw_order[: len(attempts)]
    assert [a["draw"] for a in attempts] == list(range(1, len(attempts) + 1))
    used_elsewhere = mq.author_gold()
    for a in attempts:
        assert a["fact_id"] in FACTS and a["sentence"] == FACTS[a["fact_id"]]["sentence"]
        assert a["fact_id"] not in used_elsewhere
        assert FACTS[a["fact_id"]]["doc_id"] not in mq.PARAPHRASE_SKIP_DOCS
        assert a["question"].strip().endswith("?")
    spent = sum(a["cost_usd"] for a in attempts) + sum(p["cost_usd"] for p in log["probe_calls"])
    assert log["total_cost_usd"] == pytest.approx(spent, abs=1e-4)
    assert spent <= mq.PARAPHRASE_BUDGET_USD
    assert set(mq.DROPPED) <= {a["fact_id"] for a in attempts}
    assert set(mq.KEPT_WITH_NOTE) <= {a["fact_id"] for a in attempts} - set(mq.DROPPED)
    assert len(attempts) - len(mq.DROPPED) >= mq.PARAPHRASE_COUNT
    assert log["prompt_sha256_16"] == mq.prompt_sha()
    assert not (set(log) & {"session_id", "uuid"})
    assert not any({"session_id", "uuid"} & set(a) for a in attempts)


def test_the_blind_prompt_names_no_document_and_holds_no_fact() -> None:
    prompt = mq.prompt_text().casefold()
    for spec in SPECS.values():
        assert spec.title.casefold() not in prompt
        assert spec.doc_id.casefold() not in prompt
    for f in FACTS.values():
        assert f["sentence"].casefold() not in prompt
