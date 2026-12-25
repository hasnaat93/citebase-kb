"""Build the role indexes from corpus/out into a temporary folder and compare them with data/index.

The hosted site serves the committed data/index. The test suites build their own temporary
indexes, so without this step a wrong committed index would pass them.

Compared: chunks.json and docs.json byte for byte; bm25.json and relations.json as JSON with a
small float tolerance (libm differs between platforms); the arrays in vec.npz by name and shape
and the passage ids (the numbers are not compared across platforms). Not compared: meta.json, which holds
calibrated numbers that need `--calibrate`.

Usage: python .github/scripts/compare_index.py
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ROLES = ("support", "engineer", "ops_manager", "compliance")
EXACT = ("chunks.json", "docs.json")
TOLERANT = ("bm25.json", "relations.json")
REL_TOL = 1e-6
ABS_TOL = 1e-4


def same(a: object, b: object) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        return (
            isinstance(a, int | float)
            and isinstance(b, int | float)
            and math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL)
        )
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))
    return bool(a == b)


def main() -> int:
    problems: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "build_index.py"), "--out", tmp],
            check=True,
            cwd=ROOT,
        )
        for role in ROLES:
            fresh, shipped = Path(tmp) / role, ROOT / "data" / "index" / role
            for name in EXACT:
                if (fresh / name).read_bytes() != (shipped / name).read_bytes():
                    problems.append(f"{role}/{name} differs from a fresh build")
            for name in TOLERANT:
                a = json.loads((fresh / name).read_text(encoding="utf-8"))
                b = json.loads((shipped / name).read_text(encoding="utf-8"))
                if not same(a, b):
                    problems.append(f"{role}/{name} differs from a fresh build")
            with np.load(fresh / "vec.npz") as a, np.load(shipped / "vec.npz") as b:
                shapes_a = {k: a[k].shape for k in a.files}
                shapes_b = {k: b[k].shape for k in b.files}
                ids_equal = bool(np.array_equal(a["passage_ids"], b["passage_ids"]))
            if shapes_a != shapes_b or not ids_equal:
                problems.append(
                    f"{role}/vec.npz has other arrays, shapes or passage ids than a fresh build"
                )
    for line in problems:
        print(line)
    print("data/index equals a fresh build" if not problems else "data/index is out of date")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
