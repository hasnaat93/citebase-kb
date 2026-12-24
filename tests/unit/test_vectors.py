"""Lexical-statistical vectors: LSA and hashed n-grams (plan 3.5). Not neural embeddings."""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import pytest

from citebase.config import HASH_BUCKETS, VectorMethod
from citebase.models.docs import Chunk
from citebase.retrieval.vectors import LsaIndex, NgramIndex, VectorIndex, fit_vectors
from tests.fixtures_index import fixture_docs_and_chunks, passage_id_of

METHODS: list[VectorMethod] = ["lsa", "ngram"]


@pytest.fixture(scope="module")
def chunks() -> list[Chunk]:
    docs, all_chunks = fixture_docs_and_chunks()
    visible = {d.control.doc_id for d in docs if "public" in d.control.access_groups}
    return [c for c in all_chunks if c.doc_id in visible]


@pytest.fixture(scope="module", params=METHODS)
def index(request: pytest.FixtureRequest, chunks: list[Chunk]) -> VectorIndex:
    return fit_vectors(chunks, request.param, dims=128)


def test_fit_dispatch_and_shapes(chunks: list[Chunk]) -> None:
    lsa = fit_vectors(chunks, "lsa", dims=128)
    ngram = fit_vectors(chunks, "ngram")
    assert isinstance(lsa, LsaIndex) and lsa.method == "lsa"
    assert isinstance(ngram, NgramIndex) and ngram.method == "ngram"
    assert lsa.passage_ids == ngram.passage_ids == [c.passage_id for c in chunks]
    # LSA dims are clipped to the rank, which a handful of chunks cannot exceed
    assert 1 <= lsa.dims <= len(chunks) < 128
    assert lsa.chunk_matrix().shape == (len(chunks), lsa.dims)
    assert lsa.chunk_matrix().dtype == np.float64
    assert ngram.dims == HASH_BUCKETS
    assert ngram.chunk_matrix().shape == (len(chunks), HASH_BUCKETS)
    assert ngram.chunk_matrix().dtype == np.float32


def test_requested_dims_are_respected_when_the_rank_allows(chunks: list[Chunk]) -> None:
    assert fit_vectors(chunks, "lsa", dims=3).dims == 3
    with pytest.raises(ValueError):
        fit_vectors(chunks, "lsa", dims=0)


def test_rows_are_unit_length(index: VectorIndex) -> None:
    norms = np.linalg.norm(index.chunk_matrix().astype(np.float64), axis=1)
    assert np.allclose(norms, 1.0, atol=1e-6)


def test_cosine_is_aligned_bounded_and_finds_the_matching_chunk(
    index: VectorIndex, chunks: list[Chunk]
) -> None:
    query = "calibration drift exceeds the reference probe"  # KB-009, not in this public set
    target = passage_id_of("KB-003", 0)
    scores = index.cosine(
        "An excursion is a cargo temperature above 8 C for longer than 15 minutes"
    )
    assert scores.shape == (len(chunks),)
    assert scores.min() >= 0.0 - 1e-9 and scores.max() <= 1.0 + 1e-9
    assert index.passage_ids[int(np.argmax(scores))] == target
    assert index.cosine(query).shape == (len(chunks),)


def test_fold_in_of_a_chunks_own_text_is_close_to_one(
    index: VectorIndex, chunks: list[Chunk]
) -> None:
    for chunk in chunks:
        scores = index.cosine(chunk.text)
        best = int(np.argmax(scores))
        assert index.passage_ids[best] == chunk.passage_id
        assert scores[best] > 0.9


def test_cosines_are_never_negative_and_never_negative_zero(
    index: VectorIndex, chunks: list[Chunk]
) -> None:
    for chunk in chunks:
        for query in (chunk.text, "alarm excursion", "trailer sensor battery"):
            scores = index.cosine(query)
            assert scores.min() >= 0.0
            assert not np.signbit(scores).any()


def test_no_known_terms_gives_zeros(index: VectorIndex) -> None:
    for query in ("", "the and of", "!!! ???", "ok"):
        assert not index.cosine(query).any(), query


def test_lsa_ignores_words_it_never_saw() -> None:
    docs, all_chunks = fixture_docs_and_chunks()
    support_docs = {d.control.doc_id for d in docs if "public" in d.control.access_groups}
    lsa = fit_vectors([c for c in all_chunks if c.doc_id in support_docs], "lsa")
    assert not lsa.cosine("qk3fa9c1d2e0 zzzz").any()
    # one known word is enough to match; the unknown one is ignored, not penalised
    mixed = lsa.cosine("alarm qk3fa9c1d2e0")
    assert np.allclose(mixed, lsa.cosine("alarm"))
    assert mixed.max() > 0.0


def test_ngram_random_token_stays_far_below_a_real_match(chunks: list[Chunk]) -> None:
    ngram = fit_vectors(chunks, "ngram")
    real = float(ngram.cosine("door stays open alarm trailer").max())
    for token in ("qk3fa9c1d2e0", "qk9f8e7d6c5b", "zzzxqvjw"):
        assert float(ngram.cosine(token).max()) < 0.1 < real


def test_ngram_catches_a_typo_that_lsa_cannot(chunks: list[Chunk]) -> None:
    ngram = fit_vectors(chunks, "ngram")
    lsa = fit_vectors(chunks, "lsa")
    scores = ngram.cosine("excurzion temprature")
    assert ngram.passage_ids[int(np.argmax(scores))] == passage_id_of("KB-003", 0)
    assert scores.max() > 0.1
    assert not lsa.cosine("excurzion temprature").any()


def test_fit_uses_only_the_chunks_it_is_given() -> None:
    """The salary passage is outside the fitted set, so none of its words exist in the vectors."""
    docs, all_chunks = fixture_docs_and_chunks()
    open_ids = {d.control.doc_id for d in docs if "public" in d.control.access_groups}
    lsa = fit_vectors([c for c in all_chunks if c.doc_id in open_ids], "lsa")
    assert isinstance(lsa, LsaIndex)
    assert "salary" not in lsa.vocab and "dairy" not in lsa.vocab
    everything = fit_vectors(all_chunks, "lsa")
    assert isinstance(everything, LsaIndex)
    assert "salary" in everything.vocab  # negative control: the check can fail


def test_lsa_sign_convention_and_determinism(chunks: list[Chunk]) -> None:
    a, b = fit_vectors(chunks, "lsa"), fit_vectors(chunks, "lsa")
    assert isinstance(a, LsaIndex) and isinstance(b, LsaIndex)
    assert np.array_equal(a.components, b.components) and np.array_equal(a.docvecs, b.docvecs)
    for j in range(a.components.shape[1]):
        column = a.components[:, j].astype(np.float64)
        assert column[int(np.argmax(np.abs(column)))] > 0


def test_ngram_is_deterministic_across_fits(chunks: list[Chunk]) -> None:
    a, b = fit_vectors(chunks, "ngram"), fit_vectors(chunks, "ngram")
    assert isinstance(a, NgramIndex) and isinstance(b, NgramIndex)
    for name in ("df", "indptr", "rows", "data"):
        assert np.array_equal(getattr(a, name), getattr(b, name)), name


@pytest.mark.parametrize("method", METHODS)
def test_save_load_round_trip_is_exact(
    method: VectorMethod, chunks: list[Chunk], tmp_path: Path
) -> None:
    built = fit_vectors(chunks, method)
    path = tmp_path / "vec.npz"
    built.save(path)
    loaded = VectorIndex.load(path)
    assert type(loaded) is type(built) and loaded.method == method
    assert loaded.passage_ids == built.passage_ids and loaded.dims == built.dims
    for query in ("door alarm minutes", "excursion notified customer", "qk3fa9c1d2e0", ""):
        assert np.array_equal(loaded.cosine(query), built.cosine(query)), query
    assert np.array_equal(loaded.chunk_matrix(), built.chunk_matrix())


@pytest.mark.parametrize("method", METHODS)
def test_file_has_no_pickle_records_the_method_and_is_byte_stable(
    method: VectorMethod, chunks: list[Chunk], tmp_path: Path
) -> None:
    built = fit_vectors(chunks, method)
    first, second = tmp_path / "a.npz", tmp_path / "b.npz"
    built.save(first)
    built.save(second)
    assert first.read_bytes() == second.read_bytes()
    with np.load(first, allow_pickle=False) as data:
        assert str(data["method"]) == method
        assert data["passage_ids"].dtype.kind == "U"
        assert all(data[name].dtype.kind != "O" for name in data.files)
    with zipfile.ZipFile(first) as archive:
        assert all(i.date_time == (2026, 1, 1, 0, 0, 0) for i in archive.infolist())


def test_load_rejects_an_unknown_method(chunks: list[Chunk], tmp_path: Path) -> None:
    path = tmp_path / "vec.npz"
    fit_vectors(chunks, "lsa").save(path)
    with np.load(path, allow_pickle=False) as data:
        arrays = {name: data[name] for name in data.files}
    arrays["method"] = np.array("neural")
    np.savez(tmp_path / "bad.npz", **arrays)
    with pytest.raises(ValueError):
        VectorIndex.load(tmp_path / "bad.npz")


def test_fitting_nothing_is_an_error() -> None:
    for method in METHODS:
        with pytest.raises(ValueError):
            fit_vectors([], method)
    with pytest.raises(ValueError):
        fit_vectors([], "word2vec")  # type: ignore[arg-type]
