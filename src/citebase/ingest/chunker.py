"""Page first, then section, then window (<= CHUNK_WORDS, sentence-bounded, no overlap).

Owner: ingest worker. A chunk never crosses a page. Section path comes from numbered headings.
"""

from __future__ import annotations

import hashlib

from citebase.config import PASSAGE_ID_PREFIX
from citebase.ingest.parsers import ParsedDoc
from citebase.models.docs import Chunk, DocRecord


def normalise_for_id(text: str) -> str:
    return " ".join(text.split())


def make_passage_id(doc_id: str, ordinal: int, text: str) -> str:
    """'p_' + 8 hex of sha1(doc_id + ordinal + normalised text). Never a global counter, so an id
    does not depend on any other document (plan 3.2). This is the contract: do not change it."""
    blob = f"{doc_id}\x1f{ordinal}\x1f{normalise_for_id(text)}".encode()
    return PASSAGE_ID_PREFIX + hashlib.sha1(blob).hexdigest()[:8]


def chunk_document(doc: ParsedDoc, chunk_words: int | None = None) -> tuple[DocRecord, list[Chunk]]:
    """Return the DocRecord (with outline) and the chunks. Chunk.acl is copied from the control
    block. untrusted_flag is filled by calling ingest.injection.scan_injection on the text."""
    raise NotImplementedError
