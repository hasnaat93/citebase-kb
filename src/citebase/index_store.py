"""RoleIndex: the in-memory form of data/index/<role>/ and its on-disk contract.

Files in data/index/<role>/:
  docs.json       {doc_id: DocRecord}                       (sorted keys, 2-space indent, trailing newline)
  chunks.json     [Chunk, ...] in (doc_id, ordinal) order
  bm25.json       retrieval.bm25.Bm25Index.to_dict()         (statistics from the visible set only)
  vec.npz         retrieval.vectors.VectorIndex.save()       (numpy arrays; no pickle)
  relations.json  Relations
  meta.json       RoleIndexMeta
JSON files are written with sorted keys and a fixed float repr so builds are byte-stable.
Loading never falls back to another role's index or to a global one.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from citebase.config import INDEX_DIR, ROLES, Role
from citebase.models.docs import Chunk, DocRecord
from citebase.models.index import Relations, RoleIndexMeta
from citebase.retrieval.bm25 import Bm25Index
from citebase.retrieval.vectors import VectorIndex


@dataclass
class RoleIndex:
    meta: RoleIndexMeta
    docs: dict[str, DocRecord]
    chunks: list[Chunk]
    bm25: Bm25Index
    vectors: VectorIndex
    relations: Relations
    chunk_by_id: dict[str, Chunk] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.chunk_by_id:
            self.chunk_by_id = {c.passage_id: c for c in self.chunks}

    @property
    def role(self) -> Role:
        return self.meta.role


def dump_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def write_role_index(index: RoleIndex, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "docs.json").write_text(
        dump_json({k: v.model_dump(mode="json") for k, v in sorted(index.docs.items())}),
        encoding="utf-8",
        newline="\n",
    )
    (out_dir / "chunks.json").write_text(
        dump_json([c.model_dump(mode="json") for c in index.chunks]), encoding="utf-8", newline="\n"
    )
    (out_dir / "bm25.json").write_text(
        dump_json(index.bm25.to_dict()), encoding="utf-8", newline="\n"
    )
    index.vectors.save(out_dir / "vec.npz")
    (out_dir / "relations.json").write_text(
        dump_json(index.relations.model_dump(mode="json")), encoding="utf-8", newline="\n"
    )
    (out_dir / "meta.json").write_text(
        dump_json(index.meta.model_dump(mode="json")), encoding="utf-8", newline="\n"
    )
    return out_dir


def read_role_index(role: Role, index_dir: Path | None = None) -> RoleIndex:
    """Load data/index/<role>/. Raises FileNotFoundError for a missing role folder; never falls
    back to another folder."""
    if role not in ROLES:
        raise ValueError("unknown role")
    base = (index_dir or INDEX_DIR) / role
    meta = RoleIndexMeta.model_validate_json((base / "meta.json").read_text(encoding="utf-8"))
    if meta.role != role:
        raise ValueError("index folder does not belong to this role")
    docs_raw = json.loads((base / "docs.json").read_text(encoding="utf-8"))
    chunks_raw = json.loads((base / "chunks.json").read_text(encoding="utf-8"))
    return RoleIndex(
        meta=meta,
        docs={k: DocRecord.model_validate(v) for k, v in docs_raw.items()},
        chunks=[Chunk.model_validate(c) for c in chunks_raw],
        bm25=Bm25Index.from_dict(json.loads((base / "bm25.json").read_text(encoding="utf-8"))),
        vectors=VectorIndex.load(base / "vec.npz"),
        relations=Relations.model_validate_json(
            (base / "relations.json").read_text(encoding="utf-8")
        ),
    )


@lru_cache(maxsize=8)
def _cached(role: Role, index_dir: str) -> RoleIndex:
    return read_role_index(role, Path(index_dir))


def load_role_index(role: Role, index_dir: Path | None = None) -> RoleIndex:
    """Cached per (role, folder). The hosted function loads each role once per instance."""
    return _cached(role, str((index_dir or INDEX_DIR).resolve()))


def clear_index_cache() -> None:
    _cached.cache_clear()
