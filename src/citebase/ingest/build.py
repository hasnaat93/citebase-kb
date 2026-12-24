"""Build data/index/<role>/ from corpus/out (plan 3.1, 3.2). Owner: ingest worker.

For each role: keep only documents whose access groups intersect the role's groups, then compute
EVERYTHING (BM25 statistics, vector basis, relations, floor, meta) inside that visible set.
Deterministic: two builds give byte-equal JSON and array-equal vec.npz.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from citebase.config import Role
from citebase.models.docs import Chunk, DocRecord


def load_corpus(corpus_dir: Path) -> tuple[list[DocRecord], list[Chunk]]:
    """Parse every file in corpus_dir (sorted by name) and chunk it."""
    raise NotImplementedError


def build_role_index(
    role: Role,
    docs: Sequence[DocRecord],
    chunks: Sequence[Chunk],
    out_dir: Path,
    *,
    corpus_digest: str = "",
) -> Path:
    """Filter to the role's visible documents, compute statistics, relations and vectors using
    only that set, write the six files via index_store.write_role_index, return the folder."""
    raise NotImplementedError


def build_all(
    corpus_dir: Path, index_dir: Path, roles: Sequence[Role] | None = None
) -> dict[Role, Path]:
    raise NotImplementedError
