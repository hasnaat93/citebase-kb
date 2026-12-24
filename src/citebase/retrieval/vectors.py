"""Lexical-statistical vectors (plan 3.5). NOT neural embeddings; say so wherever they appear.

Owner: retrieval worker. Two methods, both pure numpy, fitted per role index on that role's
visible chunks only:

  lsa    TF-IDF over the tokenizer's terms, then truncated SVD (numpy). Chunk vectors are the rows
         of X @ V_k. A query is folded in as q @ V_k. Terms the index never saw are ignored; a
         query with no known term gets cosine zero everywhere. The number of dimensions is
         clipped to the numerical rank, so a small index gets fewer than asked.
  ngram  hashed character 3 to 5 gram TF-IDF (config.HASH_BUCKETS buckets, bucket = crc32 of the
         gram, never the salted builtin hash). Sparse: stored column-major (one column per
         bucket). The query norm counts every query gram, seen or not, so words the index has never
         seen pull the cosine down.

Weights: tf = 1 + ln(count), idf = ln((1 + N) / (1 + df)) + 1, rows L2-normalised.

Determinism: every stored array has the dtype it is used with in memory. After fit() the index
holds exactly what load() reconstructs, so a built and a loaded index give identical cosines.
LSA components get a fixed sign (largest absolute entry positive).

vec.npz layout (written by save(), no pickle, written with a fixed zip timestamp so two saves of
the same index are byte-equal):
  common  method (unicode scalar "lsa" | "ngram"), format_version (int), passage_ids (unicode)
  lsa     vocab (unicode, sorted), df (int32, per term), components (float32, terms x dims),
          docvecs (float32, chunks x dims, unit rows)
  ngram   df (int32, per bucket), indptr (int32, buckets + 1), rows (int32, chunk index),
          data (float32, unit-row TF-IDF weight); column b holds rows[indptr[b]:indptr[b+1]]
"""

from __future__ import annotations

import io
import math
import re
import zipfile
import zlib
from abc import ABC, abstractmethod
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from citebase.config import FIXED_TIMESTAMP, HASH_BUCKETS, NGRAM_RANGE, VectorMethod
from citebase.models.docs import Chunk
from citebase.retrieval.tokenize import STOPWORDS, normalise_text, tokenize

FORMAT_VERSION = 1
_WORD_RE = re.compile(r"[^\W_]+")


def _idf(df: np.ndarray, n_chunks: int) -> np.ndarray:
    return np.log((1.0 + n_chunks) / (1.0 + df.astype(np.float64))) + 1.0


def _unit_rows(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return np.divide(matrix, norms, out=np.zeros_like(matrix), where=norms > 0)


class VectorIndex(ABC):
    method: VectorMethod
    passage_ids: list[str]

    @property
    @abstractmethod
    def dims(self) -> int:
        """Number of dimensions actually used (LSA: after clipping; ngram: bucket count)."""

    @abstractmethod
    def cosine(self, query: str) -> np.ndarray:
        """Cosine of the query to every chunk, aligned with passage_ids, in [0, 1] (a negative
        LSA cosine means unrelated and is reported as 0). All zeros if the query has no known
        terms (an unknown word must not match anything)."""

    @abstractmethod
    def chunk_matrix(self) -> np.ndarray:
        """Row-normalised chunk vectors, shape (n_chunks, d), for conflict detection. lsa:
        float64 with d = dims. ngram: float32 with d = HASH_BUCKETS (dense, about 40 MB for 300
        chunks: build-time use only, free it after use)."""

    @abstractmethod
    def _arrays(self) -> dict[str, np.ndarray]: ...

    def save(self, path: Path) -> None:
        arrays: dict[str, np.ndarray] = {
            "format_version": np.array(FORMAT_VERSION, dtype=np.int32),
            "method": np.array(self.method),
            "passage_ids": np.array(self.passage_ids, dtype="U"),
            **self._arrays(),
        }
        _write_npz(path, arrays)

    @classmethod
    def load(cls, path: Path) -> VectorIndex:
        """Dispatch on the method stored in the file."""
        with np.load(path, allow_pickle=False) as data:
            arrays = {name: data[name] for name in data.files}
        if int(arrays["format_version"]) != FORMAT_VERSION:
            raise ValueError("unsupported vec.npz format")
        method = str(arrays["method"])
        if method == "lsa":
            return LsaIndex._from_arrays(arrays)
        if method == "ngram":
            return NgramIndex._from_arrays(arrays)
        raise ValueError("unknown vector method in vec.npz")


def _write_npz(path: Path, arrays: dict[str, np.ndarray]) -> None:
    """np.savez, but with a fixed zip timestamp and entry order so the bytes are reproducible."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
        for name in sorted(arrays):
            info = zipfile.ZipInfo(f"{name}.npy", date_time=FIXED_TIMESTAMP)
            info.compress_type = zipfile.ZIP_STORED
            info.create_system = 3
            info.external_attr = 0o600 << 16
            buffer = io.BytesIO()
            np.lib.format.write_array(
                buffer, np.asarray(arrays[name], order="C"), allow_pickle=False
            )
            archive.writestr(info, buffer.getvalue())


# ---------------------------------------------------------------------- LSA
class LsaIndex(VectorIndex):
    method: VectorMethod = "lsa"

    def __init__(
        self,
        passage_ids: list[str],
        vocab: list[str],
        df: np.ndarray,
        components: np.ndarray,
        docvecs: np.ndarray,
    ) -> None:
        self.passage_ids = passage_ids
        self.vocab = vocab
        self.df = df
        self.components = components  # float32 (terms, dims)
        self.docvecs = docvecs  # float32 (chunks, dims), unit rows
        self._term_index = {t: i for i, t in enumerate(vocab)}
        self._idf = _idf(df, len(passage_ids))
        self._components64 = components.astype(np.float64)
        self._docvecs64 = docvecs.astype(np.float64)

    @property
    def dims(self) -> int:
        return int(self.components.shape[1])

    @classmethod
    def fit(cls, chunks: Sequence[Chunk], dims: int) -> LsaIndex:
        if not chunks:
            raise ValueError("no chunks to fit")
        if dims < 1:
            raise ValueError("dims must be positive")
        counts = [Counter(tokenize(c.text)) for c in chunks]
        vocab = sorted({t for c in counts for t in c})
        if not vocab:
            raise ValueError("no terms to fit")
        index = {t: i for i, t in enumerate(vocab)}
        n = len(chunks)
        tf = np.zeros((n, len(vocab)), dtype=np.float64)
        for row, c in enumerate(counts):
            for term, count in c.items():
                tf[row, index[term]] = 1.0 + math.log(count)
        df = (tf > 0).sum(axis=0).astype(np.int32)
        x = _unit_rows(tf * _idf(df, n))
        _u, s, vt = np.linalg.svd(x, full_matrices=False)
        rank = int(np.sum(s > 1e-10 * s[0])) if s[0] > 0 else 0
        k = max(1, min(dims, rank))
        vt = vt[:k].copy()
        for i in range(k):  # fixed sign: the largest absolute entry is positive
            if vt[i][int(np.argmax(np.abs(vt[i])))] < 0:
                vt[i] = -vt[i]
        components = vt.T.astype(np.float32)
        docvecs = _unit_rows(x @ components.astype(np.float64)).astype(np.float32)
        return cls(
            [c.passage_id for c in chunks], vocab, df, np.ascontiguousarray(components), docvecs
        )

    def _query_vector(self, query: str) -> np.ndarray | None:
        counts = Counter(t for t in tokenize(query) if t in self._term_index)
        if not counts:
            return None
        q = np.zeros(len(self.vocab), dtype=np.float64)
        for term, count in counts.items():
            i = self._term_index[term]
            q[i] = (1.0 + math.log(count)) * self._idf[i]
        return q

    def cosine(self, query: str) -> np.ndarray:
        out = np.zeros(len(self.passage_ids), dtype=np.float64)
        q = self._query_vector(query)
        if q is None:
            return out
        folded = q @ self._components64
        norm = float(np.linalg.norm(folded))
        if norm == 0.0:
            return out
        return np.clip(self._docvecs64 @ (folded / norm), 0.0, 1.0) + 0.0

    def chunk_matrix(self) -> np.ndarray:
        return self._docvecs64.copy()

    def _arrays(self) -> dict[str, np.ndarray]:
        return {
            "vocab": np.array(self.vocab, dtype="U"),
            "df": self.df,
            "components": self.components,
            "docvecs": self.docvecs,
        }

    @classmethod
    def _from_arrays(cls, arrays: dict[str, np.ndarray]) -> LsaIndex:
        return cls(
            [str(p) for p in arrays["passage_ids"]],
            [str(t) for t in arrays["vocab"]],
            arrays["df"].astype(np.int32),
            arrays["components"].astype(np.float32),
            arrays["docvecs"].astype(np.float32),
        )


# ---------------------------------------------------------------------- hashed char n-grams
def _grams(text: str) -> Counter[int]:
    """Bucket counts of the character 3 to 5 grams of the normalised, stopword-free text."""
    words = [w for w in _WORD_RE.findall(normalise_text(text)) if w not in STOPWORDS]
    flat = " ".join(words)
    lo, hi = NGRAM_RANGE
    counts: Counter[int] = Counter()
    for n in range(lo, hi + 1):
        for i in range(len(flat) - n + 1):
            gram = flat[i : i + n]
            if gram.strip():
                counts[zlib.crc32(gram.encode("utf-8")) % HASH_BUCKETS] += 1
    return counts


class NgramIndex(VectorIndex):
    method: VectorMethod = "ngram"

    def __init__(
        self,
        passage_ids: list[str],
        df: np.ndarray,
        indptr: np.ndarray,
        rows: np.ndarray,
        data: np.ndarray,
    ) -> None:
        self.passage_ids = passage_ids
        self.df = df
        self.indptr = indptr
        self.rows = rows
        self.data = data  # float32, unit-row TF-IDF weights
        self._idf = _idf(df, len(passage_ids))
        self._data64 = data.astype(np.float64)

    @property
    def dims(self) -> int:
        return HASH_BUCKETS

    @classmethod
    def fit(cls, chunks: Sequence[Chunk]) -> NgramIndex:
        if not chunks:
            raise ValueError("no chunks to fit")
        counts = [_grams(c.text) for c in chunks]
        n = len(chunks)
        df = np.zeros(HASH_BUCKETS, dtype=np.int32)
        for c in counts:
            for bucket in c:
                df[bucket] += 1
        idf = _idf(df, n)
        entries: list[tuple[int, int, float]] = []  # (bucket, chunk, weight)
        for row, c in enumerate(counts):
            weights = {b: (1.0 + math.log(k)) * idf[b] for b, k in c.items()}
            norm = math.sqrt(sum(w * w for w in weights.values()))
            if norm == 0.0:
                continue
            entries.extend((b, row, w / norm) for b, w in weights.items())
        entries.sort()
        buckets = np.array([e[0] for e in entries], dtype=np.int64)
        indptr = np.zeros(HASH_BUCKETS + 1, dtype=np.int64)
        np.add.at(indptr, buckets + 1, 1)
        indptr = np.cumsum(indptr).astype(np.int32)
        return cls(
            [c.passage_id for c in chunks],
            df,
            indptr,
            np.array([e[1] for e in entries], dtype=np.int32),
            np.array([e[2] for e in entries], dtype=np.float32),
        )

    def cosine(self, query: str) -> np.ndarray:
        out = np.zeros(len(self.passage_ids), dtype=np.float64)
        counts = _grams(query)
        if not counts:
            return out
        weights = {b: (1.0 + math.log(k)) * self._idf[b] for b, k in counts.items()}
        norm = math.sqrt(sum(w * w for w in weights.values()))
        for bucket, weight in weights.items():
            lo, hi = int(self.indptr[bucket]), int(self.indptr[bucket + 1])
            if lo != hi:
                out[self.rows[lo:hi]] += self._data64[lo:hi] * (weight / norm)
        return np.clip(out, 0.0, 1.0)

    def chunk_matrix(self) -> np.ndarray:
        matrix = np.zeros((len(self.passage_ids), HASH_BUCKETS), dtype=np.float32)
        for bucket in np.nonzero(np.diff(self.indptr))[0]:
            lo, hi = int(self.indptr[bucket]), int(self.indptr[bucket + 1])
            matrix[self.rows[lo:hi], bucket] = self.data[lo:hi]
        return matrix

    def _arrays(self) -> dict[str, np.ndarray]:
        return {"df": self.df, "indptr": self.indptr, "rows": self.rows, "data": self.data}

    @classmethod
    def _from_arrays(cls, arrays: dict[str, np.ndarray]) -> NgramIndex:
        return cls(
            [str(p) for p in arrays["passage_ids"]],
            arrays["df"].astype(np.int32),
            arrays["indptr"].astype(np.int32),
            arrays["rows"].astype(np.int32),
            arrays["data"].astype(np.float32),
        )


def fit_vectors(chunks: Sequence[Chunk], method: VectorMethod, dims: int = 128) -> VectorIndex:
    """Fit on exactly the chunks given. `dims` applies to lsa only (clipped to the rank)."""
    if method == "lsa":
        return LsaIndex.fit(chunks, dims)
    if method == "ngram":
        return NgramIndex.fit(chunks)
    raise ValueError("unknown vector method")
