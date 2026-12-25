"""Build the per-role indexes from a corpus folder.

    python scripts/build_index.py [--corpus DIR] [--out DIR] [--roles support engineer ...]
                                  [--calibrate]

Defaults: --corpus corpus/out, --out data/index, all four roles. Each role gets its own folder
holding docs.json, chunks.json, bm25.json, vec.npz, relations.json and meta.json, computed from
that role's visible documents only. Needs the `build` extra (pypdf, python-docx). Without
--calibrate the evidence floor is the uncalibrated default. With --calibrate one floor is
calibrated on the dev questions of all roles (evals/questions.jsonl and
evals/keyword_questions.jsonl) in the indexes' own default mode, using the passages each index
ranks, and the same numbers are stored in every role's meta.json
(retrieval.evaluate.calibrate_index_dir). The committed data/index is built with --calibrate.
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
    ap.add_argument(
        "--calibrate", action="store_true", help="calibrate the evidence floor on the dev questions"
    )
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
    if args.calibrate:
        from citebase.retrieval.evaluate import calibrate_index_dir

        cal = calibrate_index_dir(args.out, list(built))
        f = cal.floor
        print(
            f"floor, the same for every role: min_relative_bm25={f.min_relative_bm25} "
            f"min_cosine={f.min_cosine} min_coverage={f.min_coverage} from "
            f"{cal.answerable_used} answerable dev questions ({cal.ranking_misses} ranking misses "
            f"left out); rejects {cal.unanswerable_rejected} of {cal.unanswerable_seen} "
            "unanswerable or unauthorised dev questions"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
