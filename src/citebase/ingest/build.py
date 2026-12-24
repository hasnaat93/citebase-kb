"""Build data/index/<role>/ from corpus/out (plan 3.1, 3.2).

For each role: keep only documents whose access groups intersect the role's groups, then compute
EVERYTHING (BM25 statistics, vector basis, relations, meta) inside that visible set. A document the
role cannot see is dropped before the first statistic is computed, so it cannot change any number
a role sees. The corpus is parsed once and the role builds are run one after another; the dense
vectors the relation detector needs (about 50 MB) are freed after each role.

Deterministic: two builds give byte-equal JSON and array-equal vec.npz (byte-equal vec.npz on one
machine; LSA depends on LAPACK, so compare cosines across platforms). The floor is the default one
until a later step calibrates it (see scripts/build_index.py).
"""

from __future__ import annotations

import gc
import hashlib
from collections.abc import Sequence
from pathlib import Path

from citebase.config import ROLE_GROUPS, ROLES, Role
from citebase.index_store import write_role_index
from citebase.ingest.chunker import chunk_document
from citebase.ingest.parsers import parse_file
from citebase.ingest.relations import compute_relations, fit_relation_vectors
from citebase.models.docs import Chunk, DocRecord
from citebase.models.index import FloorParams
from citebase.retrieval.indexing import make_role_index

CORPUS_SUFFIXES = (".pdf", ".docx", ".md", ".txt")


def corpus_files(corpus_dir: Path) -> list[Path]:
    """The document files of a corpus folder, sorted by name. Other files (facts.json) are not
    documents."""
    return sorted(
        p for p in corpus_dir.iterdir() if p.is_file() and p.suffix.lower() in CORPUS_SUFFIXES
    )


def load_corpus(corpus_dir: Path) -> tuple[list[DocRecord], list[Chunk]]:
    """Parse every file in corpus_dir (sorted by name) and chunk it."""
    docs: list[DocRecord] = []
    chunks: list[Chunk] = []
    for path in corpus_files(corpus_dir):
        record, doc_chunks = chunk_document(parse_file(path))
        docs.append(record)
        chunks.extend(doc_chunks)
    return docs, chunks


def corpus_digest(corpus_dir: Path, source_files: Sequence[str]) -> str:
    """sha1 over file name and bytes of the given files, in sorted name order."""
    digest = hashlib.sha1()
    for name in sorted(source_files):
        digest.update(name.encode("utf-8") + b"\0")
        digest.update((corpus_dir / name).read_bytes())
    return digest.hexdigest()


def visible_documents(
    role: Role, docs: Sequence[DocRecord], chunks: Sequence[Chunk]
) -> tuple[list[DocRecord], list[Chunk]]:
    """Documents the role may see and their chunks, chunks in (doc_id, ordinal) order."""
    groups = ROLE_GROUPS[role]
    seen = [d for d in docs if not groups.isdisjoint(d.control.access_groups)]
    ids = {d.control.doc_id for d in seen}
    return seen, sorted((c for c in chunks if c.doc_id in ids), key=lambda c: (c.doc_id, c.ordinal))


def build_role_index(
    role: Role,
    docs: Sequence[DocRecord],
    chunks: Sequence[Chunk],
    out_dir: Path,
    *,
    corpus_digest: str = "",
    floor: FloorParams | None = None,
) -> Path:
    """Filter to the role's visible documents, compute statistics, relations and vectors using
    only that set, write the six files to out_dir/<role>/ and return that folder. `out_dir` is
    the index root (what read_role_index takes as index_dir)."""
    visible_docs, visible_chunks = visible_documents(role, docs, chunks)
    if not visible_chunks:
        raise ValueError("the role sees no passages")
    vectors = fit_relation_vectors(visible_chunks)
    try:
        relations = compute_relations(visible_docs, visible_chunks, vectors)
    finally:
        del vectors
        gc.collect()
    index = make_role_index(
        role,
        visible_docs,
        visible_chunks,
        relations,
        corpus_digest=corpus_digest,
        floor=floor,
    )
    return write_role_index(index, out_dir / role)


def build_all(
    corpus_dir: Path, index_dir: Path, roles: Sequence[Role] | None = None
) -> dict[Role, Path]:
    """Build the role indexes (all four by default) from the files in corpus_dir into
    index_dir/<role>/."""
    docs, chunks = load_corpus(corpus_dir)
    built: dict[Role, Path] = {}
    for role in roles or ROLES:
        visible, _ = visible_documents(role, docs, chunks)
        digest = corpus_digest(corpus_dir, [d.source_file for d in visible])
        built[role] = build_role_index(role, docs, chunks, index_dir, corpus_digest=digest)
        gc.collect()
    return built
