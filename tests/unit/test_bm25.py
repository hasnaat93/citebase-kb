"""BM25 against a hand-computed 5-chunk fixture (AC3)."""

from __future__ import annotations

import json
import math

import pytest

from citebase.ingest.chunker import make_passage_id
from citebase.models.docs import Chunk
from citebase.retrieval.bm25 import Bm25Index

TEXTS = {
    "a": "alpha alpha beta",
    "b": "alpha gamma gamma gamma",
    "c": "beta delta",
    "d": "delta delta delta delta epsilon",
    "e": "gamma epsilon",
}
# N = 5, lengths 3 4 2 5 2, avgdl = 3.2. alpha: df 2, gamma: df 2, both idf = ln(1 + 3.5/2.5).
IDF_DF2 = math.log(2.4)


def make_chunks(texts: dict[str, str]) -> tuple[list[Chunk], dict[str, str]]:
    chunks: list[Chunk] = []
    ids: dict[str, str] = {}
    for ordinal, (key, text) in enumerate(texts.items()):
        pid = make_passage_id("KB-001", ordinal, text)
        ids[key] = pid
        chunks.append(
            Chunk(
                passage_id=pid,
                doc_id="KB-001",
                ordinal=ordinal,
                text=text,
                char_start=0,
                char_end=len(text),
                acl=("public",),
            )
        )
    return chunks, ids


def reference(query_terms: list[str], key: str) -> float:
    """Straight transcription of the BM25 formula, independent of the module."""
    tokens = {k: v.split() for k, v in TEXTS.items()}
    n = len(tokens)
    avgdl = sum(len(t) for t in tokens.values()) / n
    score = 0.0
    for term in sorted(set(query_terms)):
        df = sum(1 for t in tokens.values() if term in t)
        if df == 0:
            continue
        idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
        tf = tokens[key].count(term)
        if tf:
            score += idf * tf * 2.2 / (tf + 1.2 * (1 - 0.75 + 0.75 * len(tokens[key]) / avgdl))
    return score


@pytest.fixture(scope="module")
def built() -> tuple[Bm25Index, dict[str, str]]:
    chunks, ids = make_chunks(TEXTS)
    return Bm25Index.build(chunks), ids


def test_statistics_come_from_the_given_chunks(built: tuple[Bm25Index, dict[str, str]]) -> None:
    index, _ = built
    assert index.n_chunks == 5
    assert index.avgdl == pytest.approx(3.2)
    assert index.idf("alpha") == pytest.approx(IDF_DF2, abs=1e-12)
    assert index.idf("beta") == pytest.approx(IDF_DF2, abs=1e-12)
    assert index.idf("epsilon") == pytest.approx(IDF_DF2, abs=1e-12)
    assert index.idf("nowhere") == 0.0


def test_hand_computed_scores(built: tuple[Bm25Index, dict[str, str]]) -> None:
    index, ids = built
    # worked by hand: idf 0.8754687; chunk a: tf 2, dl 3 -> 0.8754687 * 2 * 2.2 / (2 + 1.14375)
    one = index.score("alpha")
    assert one[ids["a"]] == pytest.approx(1.2253081333939275, abs=1e-9)
    assert one[ids["b"]] == pytest.approx(0.7942396792488989, abs=1e-9)
    assert set(one) == {ids["a"], ids["b"]}
    two = index.score("alpha gamma")
    assert two[ids["b"]] == pytest.approx(2.100023558692004, abs=1e-9)
    assert two[ids["e"]] == pytest.approx(1.0341107233173583, abs=1e-9)
    assert two[ids["a"]] == pytest.approx(1.2253081333939275, abs=1e-9)
    assert ids["c"] not in two and ids["d"] not in two


def test_matches_the_reference_for_every_chunk_and_query(
    built: tuple[Bm25Index, dict[str, str]],
) -> None:
    index, ids = built
    for query in ("alpha", "beta delta", "gamma epsilon alpha", "delta delta", "zeta alpha"):
        scores = index.score(query)
        for key, pid in ids.items():
            expected = reference(query.split(), key)
            assert scores.get(pid, 0.0) == pytest.approx(expected, abs=1e-12), (query, key)


def test_contributions_sum_to_the_score(built: tuple[Bm25Index, dict[str, str]]) -> None:
    index, ids = built
    scores = index.score("alpha gamma epsilon beta")
    for pid in ids.values():
        total, rows = index.explain("alpha gamma epsilon beta", pid)
        assert abs(sum(r.contribution for r in rows) - total) < 1e-9
        assert total == scores.get(pid, 0.0)  # same arithmetic, same order: exactly equal
        assert [r.term for r in rows] == sorted(r.term for r in rows)
        assert all(r.tf > 0 and r.idf > 0 for r in rows)
    total, rows = index.explain("alpha gamma", ids["b"])
    assert {r.term: r.tf for r in rows} == {"alpha": 1, "gamma": 3}


def test_repeated_query_terms_count_once(built: tuple[Bm25Index, dict[str, str]]) -> None:
    index, _ = built
    assert index.score("alpha alpha alpha") == index.score("alpha")


def test_unknown_and_stopword_queries_score_nothing(
    built: tuple[Bm25Index, dict[str, str]],
) -> None:
    index, ids = built
    assert index.score("qk3fa9c1d2e0") == {}
    assert index.score("what is the") == {}
    assert index.score("") == {}
    assert index.explain("qk3fa9c1d2e0", ids["a"]) == (0.0, [])
    assert index.explain("alpha", "p_00000000") == (0.0, [])


def test_candidate_ids_restrict_scoring(built: tuple[Bm25Index, dict[str, str]]) -> None:
    index, ids = built
    only_b = index.score("alpha", [ids["b"], "p_deadbeef"])
    assert set(only_b) == {ids["b"]}
    assert only_b[ids["b"]] == index.score("alpha")[ids["b"]]  # statistics unchanged
    assert index.score("alpha", []) == {}


def test_shorter_chunk_scores_higher_for_the_same_tf() -> None:
    chunks, ids = make_chunks({"short": "alpha beta", "long": "alpha beta gamma delta epsilon"})
    scores = Bm25Index.build(chunks).score("alpha")
    assert scores[ids["short"]] > scores[ids["long"]]


def test_other_chunks_change_the_statistics() -> None:
    """Negative control: idf depends on the chunks it was built from, so an index built with an
    extra document is a different index (this is why role indexes are built per role)."""
    chunks, ids = make_chunks(TEXTS)
    more, _ = make_chunks({**TEXTS, "x": "alpha alpha alpha", "y": "alpha omega"})
    base = Bm25Index.build(chunks).score("alpha")[ids["a"]]
    with_extra = Bm25Index.build(more).score("alpha")[ids["a"]]
    assert base != pytest.approx(with_extra, abs=1e-6)


def test_duplicate_passage_ids_are_rejected() -> None:
    chunks, _ = make_chunks(TEXTS)
    with pytest.raises(ValueError):
        Bm25Index.build([chunks[0], chunks[0]])


def test_to_dict_is_plain_sorted_json_and_round_trips_exactly(
    built: tuple[Bm25Index, dict[str, str]],
) -> None:
    index, ids = built
    data = index.to_dict()
    text = json.dumps(data, sort_keys=True)
    assert text == json.dumps(data, sort_keys=True) and list(data) == sorted(data)
    assert list(data["postings"]) == sorted(data["postings"])
    assert set(data) == {"b", "doc_len", "k1", "n_chunks", "passage_ids", "postings"}
    restored = Bm25Index.from_dict(json.loads(text))
    assert json.dumps(restored.to_dict(), sort_keys=True) == text
    for query in ("alpha gamma", "delta", "epsilon beta"):
        assert restored.score(query) == index.score(query)  # bit-identical
    assert restored.explain("alpha gamma", ids["b"]) == index.explain("alpha gamma", ids["b"])


def test_from_dict_rejects_an_inconsistent_file(built: tuple[Bm25Index, dict[str, str]]) -> None:
    index, _ = built
    data = index.to_dict()
    data["n_chunks"] = 99
    with pytest.raises(ValueError):
        Bm25Index.from_dict(data)


def test_ceiling_is_the_best_score_the_terms_allow(
    built: tuple[Bm25Index, dict[str, str]],
) -> None:
    """Each known term at idf * (k1 + 1); a term the index has never seen counts with the idf of a
    term in no passage. No passage reaches the ceiling, and a longer query has a higher one."""
    index, ids = built
    unseen = math.log(1.0 + (5 + 0.5) / 0.5)
    assert index.ceiling(["alpha"]) == pytest.approx(IDF_DF2 * 2.2)
    assert index.ceiling(["alpha", "gamma"]) == pytest.approx(2 * IDF_DF2 * 2.2)
    assert index.ceiling(["zzz"]) == pytest.approx(unseen * 2.2)
    assert index.ceiling([]) == 0.0
    scores = index.score("alpha gamma", ids.values())
    assert max(scores.values()) < index.ceiling(["alpha", "gamma"])
    # the same word in a longer query gives a smaller share of a higher ceiling
    assert index.ceiling(["alpha", "delta"]) > index.ceiling(["alpha"])
