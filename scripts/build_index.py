"""Build the per-role indexes from a corpus folder (plan 3.1, 3.2).

    python scripts/build_index.py [--corpus DIR] [--out DIR] [--roles support engineer ...]

Defaults: --corpus corpus/out, --out data/index, all four roles. Each role gets its own folder
holding docs.json, chunks.json, bm25.json, vec.npz, relations.json and meta.json, computed from
that role's visible documents only. Needs the `build` extra (pypdf, python-docx). The evidence
floor is the default one here; a later step calibrates it on the dev questions.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from citebase.config import CORPUS_DIR, INDEX_DIR, ROLES, Role  # noqa: E402
from citebase.index_store import read_role_index  # noqa: E402
from citebase.ingest.build import build_all  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=CORPUS_DIR, help="folder with the documents")
    ap.add_argument("--out", type=Path, default=INDEX_DIR, help="index root (one folder per role)")
    ap.add_argument("--roles", nargs="*", choices=ROLES, help="default: all four")
    args = ap.parse_args(argv)
    if not args.corpus.is_dir():
        ap.error(f"corpus folder not found: {args.corpus.name}")
    roles: list[Role] | None = list(args.roles) if args.roles else None
    built = build_all(args.corpus, args.out, roles)
    for role, folder in built.items():
        index = read_role_index(role, args.out)
        rel = index.relations
        print(
            f"{role}: {index.meta.n_docs} documents, {index.meta.n_chunks} passages, "
            f"{len(rel.superseded)} superseded, {len(rel.conflicts)} conflict pairs, "
            f"{len(rel.outdated_docs)} outdated -> {folder.name}/"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
