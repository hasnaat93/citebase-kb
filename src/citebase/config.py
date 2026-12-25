"""Single source of constants: roles, groups, limits, thresholds, paths.

Runtime-safe: imports only the standard library (the hosted function imports this).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Final, Literal

# ---------------------------------------------------------------- paths
# Never computed from the working directory: the hosted function and the tests
# start in unknown folders. CITEBASE_ROOT overrides (tests use temp copies).
ROOT: Final[Path] = Path(os.environ.get("CITEBASE_ROOT") or Path(__file__).resolve().parents[2])
CORPUS_DIR: Final[Path] = ROOT / "corpus" / "out"
FACTS_PATH: Final[Path] = ROOT / "corpus" / "facts.json"
INDEX_DIR: Final[Path] = ROOT / "data" / "index"
TRACES_DIR: Final[Path] = ROOT / "traces"
EVALS_DIR: Final[Path] = ROOT / "evals"
RESULTS_DIR: Final[Path] = ROOT / "evals" / "results"
QUESTIONS_PATH: Final[Path] = ROOT / "evals" / "questions.jsonl"
KEYWORD_QUESTIONS_PATH: Final[Path] = ROOT / "evals" / "keyword_questions.jsonl"

# ---------------------------------------------------------------- permission model
Role = Literal["support", "engineer", "ops_manager", "compliance"]
Group = Literal["public", "support", "engineering", "ops", "compliance", "hr"]

ROLES: Final[tuple[Role, ...]] = ("support", "engineer", "ops_manager", "compliance")
GROUPS: Final[tuple[Group, ...]] = ("public", "support", "engineering", "ops", "compliance", "hr")

ROLE_GROUPS: Final[dict[Role, frozenset[Group]]] = {
    "support": frozenset({"public", "support"}),
    "engineer": frozenset({"public", "support", "engineering"}),
    "ops_manager": frozenset({"public", "support", "ops", "hr"}),
    "compliance": frozenset({"public", "support", "engineering", "ops", "compliance"}),
}

# ---------------------------------------------------------------- the one abstention phrase
# Used by checker output, tool notes, UI, system prompt, tests. No other wording.
NOT_FOUND_PHRASE: Final[str] = "not found in the documents searched"
NOT_FOUND_ANSWER: Final[str] = "Not found in the documents searched."
INVENTED_LABEL: Final[str] = "Kestrel Cold Logistics is an invented company. Synthetic data."
FOOTER_TEXT: Final[str] = (
    "Portfolio project by Hasnat Ahmed \u00b7 synthetic data \u00b7 source on GitHub"
)
SECURITY_STATEMENT: Final[str] = (
    "The hosted role switch is a demo over public synthetic data, not a login; the claim tested "
    "here is that a trusted principal passed to retrieval cannot see ranking influence from "
    "documents outside its access list."
)

# ---------------------------------------------------------------- document control block
# Same keys, same order, in all four formats.
CONTROL_KEYS: Final[tuple[str, ...]] = (
    "Doc ID",
    "Title",
    "Family",
    "Version",
    "Status",
    "Effective from",
    "Effective to",
    "Owner",
    "Review due",
    "Supersedes",
    "Superseded by",
    "Access groups",
)
CORPUS_SEED: Final[int] = 20260101
FIXED_TIMESTAMP: Final[tuple[int, int, int, int, int, int]] = (2026, 1, 1, 0, 0, 0)
# "Today" for the outdated flag. Fixed so that builds and tests are reproducible.
AS_OF_DATE: Final[str] = "2026-01-01"

# ---------------------------------------------------------------- chunking and ids
CHUNK_WORDS: Final[int] = 180
PASSAGE_ID_PREFIX: Final[str] = "p_"
PASSAGE_ID_RE: Final[str] = r"^p_[0-9a-f]{8}$"
DOC_ID_RE: Final[str] = r"^KB-\d{3}$"
HEADING_RE: Final[str] = r"^\d+(\.\d+)*\s+\S"

# ---------------------------------------------------------------- retrieval
BM25_K1: Final[float] = 1.2
BM25_B: Final[float] = 0.75
RRF_K: Final[int] = 60
HASH_BUCKETS: Final[int] = 2**15
NGRAM_RANGE: Final[tuple[int, int]] = (3, 5)
LSA_DIMS_CANDIDATES: Final[tuple[int, ...]] = (64, 128, 256)
VectorMethod = Literal["lsa", "ngram"]
SearchMode = Literal["hybrid", "bm25", "vector"]
# Tuned values, written by evals/run_retrieval.py. Index meta records what was built.
VECTOR_METHOD: VectorMethod = "ngram"
LSA_DIMS: int = 128
DEFAULT_MODE: SearchMode = "bm25"
FLOOR_MIN_COVERAGE: Final[float] = 0.5
SNIPPET_CHARS: Final[int] = 300
DEFAULT_TOP_K: Final[int] = 5
MAX_TOP_K: Final[int] = 8
API_MAX_K: Final[int] = 10

# ---------------------------------------------------------------- relations (AC11)
# The conflict detector has its OWN vector method, fixed here and independent of the bake-off
# (the bake-off may change VECTOR_METHOD; it must not move the numbers the thresholds were tuned on).
# The thresholds were fixed by evals/run_relations.py --tune on the tuning pairs only and then
# committed. They must not change: Relations.config_hash records
# relations_config_hash(), and a test pins it.
RELATIONS_VECTOR_METHOD: Final[VectorMethod] = "ngram"
CONFLICT_COSINE_MIN: float | None = 0.5
CONFLICT_MIN_SHARED_TOPIC_TERMS: int | None = 1

# ---------------------------------------------------------------- answer checker
MAX_SENTENCES: Final[int] = 8
MAX_CITATIONS_PER_SENTENCE: Final[int] = 3
QUOTE_MIN_WORDS: Final[int] = 5
QUOTE_MAX_WORDS: Final[int] = 60
QUOTE_MIN_REDUCED_CHARS: Final[int] = 25
QUOTE_MAX_CHARS: Final[int] = 400
# Share of a sentence's content words (quantities taken out) that must occur in the cited passages
# and in the quotes. The 21 good rows of evals/checker_mutations.jsonl score at least 0.92 and 0.58;
# the values leave room below that for one paraphrase word.
CHECKER_MIN_OVERLAP: Final[float] = 0.85
CHECKER_MIN_QUOTE_OVERLAP: Final[float] = 0.55

# ---------------------------------------------------------------- agent loop
MAX_MODEL_STEPS: Final[int] = 8
MAX_TOOL_CALLS: Final[int] = 12
MAX_WALL_SECONDS: Final[float] = 90.0
MAX_INVALID_INPUT: Final[int] = 2  # the third aborts
TOOL_OUTPUT_CHARS: Final[int] = 6000
FINAL_REPAIR_RETRIES: Final[int] = 1
TOOL_CALL_CAPS: Final[dict[str, int]] = {
    "search_kb": 6,
    "read_passage": 10,
    "get_document_info": 4,
    "find_conflicts": 3,
    "verify_quote": 6,
}
DEFAULT_MODEL: Final[str] = "claude-opus-5-6"
PROMPT_VARIANTS: Final[tuple[str, ...]] = ("standard", "permissive")

# ---------------------------------------------------------------- web API
API_MAX_QUERY_CHARS: Final[int] = 300
API_MAX_BODY_BYTES: Final[int] = 4096
API_MAX_QUOTE_CHARS: Final[int] = 1200
API_MAX_RESPONSE_BYTES: Final[int] = 64 * 1024
API_CACHE_CONTROL: Final[str] = "public, s-maxage=60"


def config_snapshot() -> dict[str, object]:
    """The values that change what an index or an eval contains. Hashed into meta files."""
    return {
        "chunk_words": CHUNK_WORDS,
        "bm25": [BM25_K1, BM25_B],
        "rrf_k": RRF_K,
        "hash_buckets": HASH_BUCKETS,
        "ngram_range": list(NGRAM_RANGE),
        "vector_method": VECTOR_METHOD,
        "lsa_dims": LSA_DIMS,
        "floor_min_coverage": FLOOR_MIN_COVERAGE,
        "as_of_date": AS_OF_DATE,
    }


def _hash(obj: object) -> str:
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:12]


def config_hash() -> str:
    """Search and chunking configuration (what an index contains). Excludes the relations values."""
    return _hash(config_snapshot())


def relations_config_hash() -> str:
    """Everything the conflict and supersession detector depends on. Pinned after tuning (AC11)."""
    return _hash(
        {
            "vector": RELATIONS_VECTOR_METHOD,
            "cosine_min": CONFLICT_COSINE_MIN,
            "min_shared_topic_terms": CONFLICT_MIN_SHARED_TOPIC_TERMS,
            "as_of_date": AS_OF_DATE,
            "chunk_words": CHUNK_WORDS,
        }
    )
