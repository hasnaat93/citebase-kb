"""BM25, own code (AC3).

k1 = config.BM25_K1, b = config.BM25_B, idf = ln(1 + (N - df + 0.5) / (df + 0.5)); N, df and
avgdl come from the chunks given to build() and nothing else.

Per term: contribution = idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl)).
A chunk's score is the sum of the contributions of the DISTINCT query terms, added in sorted term
order. score() and explain() use the same arithmetic in the same order, so they agree exactly.

to_dict()/from_dict() are the bm25.json contract. Only integers are stored (N, document lengths,
postings with term frequencies); df, idf and avgdl are derived on load. A built index and a loaded
one therefore score bit-identically.

    {"b": 0.75, "k1": 1.2, "n_chunks": int, "passage_ids": [...], "doc_len": [...],
     "postings": {term: [[chunk_index, tf], ...]}}      keys sorted, postings sorted by index
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any

from citebase.config import BM25_B, BM25_K1
from citebase.models.docs import Chunk
from citebase.models.search import TermContribution
from citebase.retrieval.tokenize import content_words, tokenize


class Bm25Index:
    def __init__(
        self,
        passage_ids: list[str],
        doc_len: list[int],
        postings: dict[str, list[tuple[int, int]]],
        k1: float = BM25_K1,
        b: float = BM25_B,
    ) -> None:
        if len(passage_ids) != len(doc_len):
            raise ValueError("passage_ids and doc_len differ in length")
        self.passage_ids = passage_ids
        self.doc_len = doc_len
        self.postings = postings
        self.k1 = k1
        self.b = b
        self.n_chunks = len(passage_ids)
        self.avgdl = (sum(doc_len) / self.n_chunks) if self.n_chunks else 0.0
        self._index_of = {pid: i for i, pid in enumerate(passage_ids)}
        self._idf = {
            term: math.log(1.0 + (self.n_chunks - len(rows) + 0.5) / (len(rows) + 0.5))
            for term, rows in postings.items()
        }

    @classmethod
    def build(cls, chunks: Sequence[Chunk]) -> Bm25Index:
        passage_ids = [c.passage_id for c in chunks]
        if len(set(passage_ids)) != len(passage_ids):
            raise ValueError("duplicate passage ids")
        doc_len: list[int] = []
        postings: dict[str, list[tuple[int, int]]] = {}
        for i, chunk in enumerate(chunks):
            tokens = tokenize(chunk.text)
            doc_len.append(len(tokens))
            for term, tf in sorted(Counter(tokens).items()):
                postings.setdefault(term, []).append((i, tf))
        return cls(passage_ids, doc_len, postings)

    # ------------------------------------------------------------------ vocabulary
    def has_term(self, term: str) -> bool:
        return term in self.postings

    def idf(self, term: str) -> float:
        return self._idf.get(term, 0.0)

    def ceiling(self, terms: Iterable[str]) -> float:
        """The best score a passage could reach for these distinct query terms: each term at its
        limit idf * (k1 + 1), as term frequency grows. A term this index has never seen counts
        with the idf of a term that occurs in no passage, so a word that is not in the role's
        documents makes the ceiling higher and every score relative to it lower."""
        unseen = math.log(1.0 + (self.n_chunks + 0.5) / 0.5)
        return sum(self._idf.get(t, unseen) for t in terms) * (self.k1 + 1.0)

    # ------------------------------------------------------------------ scoring
    def _contribution(self, term: str, tf: int, doc_len: int) -> float:
        norm = self.k1 * (1.0 - self.b + self.b * doc_len / self.avgdl)
        return self._idf[term] * tf * (self.k1 + 1.0) / (tf + norm)

    def _query_terms(self, query: str) -> list[str]:
        return sorted(t for t in content_words(query) if t in self.postings)

    def score(self, query: str, candidate_ids: Iterable[str] | None = None) -> dict[str, float]:
        """passage_id -> score, only for chunks with a non-zero score among the candidates."""
        allowed: set[int] | None = None
        if candidate_ids is not None:
            allowed = {self._index_of[p] for p in candidate_ids if p in self._index_of}
        sums: dict[int, float] = {}
        for term in self._query_terms(query):
            for idx, tf in self.postings[term]:
                if allowed is not None and idx not in allowed:
                    continue
                sums[idx] = sums.get(idx, 0.0) + self._contribution(term, tf, self.doc_len[idx])
        return {self.passage_ids[i]: s for i, s in sorted(sums.items()) if s > 0.0}

    def explain(self, query: str, passage_id: str) -> tuple[float, list[TermContribution]]:
        """Score and per-term contributions; contributions sum to the score (within 1e-9). Only
        terms that occur in the chunk are listed. An unknown passage id gives (0.0, [])."""
        idx = self._index_of.get(passage_id)
        if idx is None:
            return 0.0, []
        tf_by_term = {t: dict(self.postings[t]) for t in self._query_terms(query)}
        rows: list[TermContribution] = []
        total = 0.0
        for term, tfs in tf_by_term.items():
            tf = tfs.get(idx)
            if tf is None:
                continue
            value = self._contribution(term, tf, self.doc_len[idx])
            total += value
            rows.append(TermContribution(term=term, idf=self._idf[term], tf=tf, contribution=value))
        return total, rows

    # ------------------------------------------------------------------ files
    def to_dict(self) -> dict[str, Any]:
        return {
            "b": self.b,
            "doc_len": list(self.doc_len),
            "k1": self.k1,
            "n_chunks": self.n_chunks,
            "passage_ids": list(self.passage_ids),
            "postings": {t: [[i, tf] for i, tf in self.postings[t]] for t in sorted(self.postings)},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Bm25Index:
        postings = {
            str(term): [(int(i), int(tf)) for i, tf in rows]
            for term, rows in data["postings"].items()
        }
        index = cls(
            [str(p) for p in data["passage_ids"]],
            [int(n) for n in data["doc_len"]],
            postings,
            k1=float(data["k1"]),
            b=float(data["b"]),
        )
        if index.n_chunks != int(data["n_chunks"]):
            raise ValueError("bm25.json is inconsistent")
        return index
