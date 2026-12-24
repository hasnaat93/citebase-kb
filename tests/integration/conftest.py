"""Fixtures shared by the integration tests.

`generated_corpus` and `built_indexes` are session-scoped, so the corpus is generated once and the
four role indexes are built once per pytest run (about 10 seconds; run the suite through the
heavy wrapper, see RULES). Both live in a temporary folder and never touch corpus/out or
data/index.

How later tests use them:

    def test_something(built_indexes: Path) -> None:
        index = read_role_index("support", built_indexes)      # data/index-style: <root>/<role>/
        hits = search(principal_for("support"), "door alarm", index=index)

`built_indexes` is a folder shaped like data/index: one sub-folder per role holding docs.json,
chunks.json, bm25.json, vec.npz, relations.json and meta.json. Treat it as read-only. A test
that needs a changed corpus (deleting a file, adding one, planting a canary) copies
`generated_corpus` into its own tmp_path, edits the copy and calls
`citebase.ingest.build.build_all(copy, tmp_path / "index")`.

`generated_corpus` is a `GeneratedCorpus`: `.path` (folder with the 32 documents), `.facts` (the
fact records the generator returned: id, doc_id, page, section_path, sentence). The corpus is made
by corpus.generate.generate with the held-out paragraphs when corpus/content/heldout.py exists, so
tests must not depend on the corpus having, or not having, them.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from citebase.ingest.build import build_all


@dataclass(frozen=True)
class GeneratedCorpus:
    path: Path
    facts: dict[str, dict[str, object]]


@pytest.fixture(scope="session")
def generated_corpus(tmp_path_factory: pytest.TempPathFactory) -> GeneratedCorpus:
    from corpus.generate import generate

    folder = tmp_path_factory.mktemp("corpus")
    facts = generate(folder)  # parses every file it writes and fails loudly on a mismatch
    return GeneratedCorpus(path=folder, facts=facts)


@pytest.fixture(scope="session")
def built_indexes(
    generated_corpus: GeneratedCorpus, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    index_root = tmp_path_factory.mktemp("index")
    build_all(generated_corpus.path, index_root)
    return index_root
