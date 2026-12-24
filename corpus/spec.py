"""Authoring contract for the synthetic corpus. Content modules produce DocSpec objects;
generate.py renders them; tests and the ingest parsers check the result against them.

Rules for authors (also enforced by tests/unit/test_corpus.py once the corpus exists):
  * Everything is invented. Company: Kestrel Cold Logistics (11 depots, about 400 reefer
    trailers). Systems: Kestrel Fleet Telemetry, the Booking API, the Dock Scheduler. Depot names
    are invented (for example Depot Nord, Depot Sued). No card-payment, issuing, APR, instalment,
    fee or settlement themes. No real company, product or person names.
  * A Heading's number is assigned by the generator ("1", "1.1", "2" ...) from `level`; write the
    title only. Every format shows the same numbered heading text.
  * A Fact's `sentence` must appear VERBATIM (same characters) inside the text of the block that
    carries it, and that sentence must fit on one page. The generator records the page it was
    rendered on and fails if the sentence is not found on the page implied by the PageBreaks.
  * Use PageBreak() to control pages in PDFs (ignored for other formats). Each PDF page must fit
    its blocks on one physical page; the generator verifies this with pypdf.
  * Fact ids are stable strings: "F-<docid>-<nn>" (for example "F-KB001-01").
  * Facts used by eval questions are fixed text, never random. Filler paragraphs may use seeded
    boilerplate but keep facts distinct from filler.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Literal

from citebase.config import CORPUS_SEED, Group
from citebase.models.docs import SourceType

DocStatus = Literal["current", "superseded", "draft"]


@dataclass(frozen=True)
class Fact:
    id: str  # "F-KB001-01"
    sentence: str  # verbatim substring of the carrying block's text


@dataclass(frozen=True)
class Heading:
    level: int  # 1 = "1 Title", 2 = "1.1 Title", 3 = "1.1.1 Title"
    title: str


@dataclass(frozen=True)
class Para:
    text: str
    facts: tuple[Fact, ...] = ()


@dataclass(frozen=True)
class Bullets:
    items: tuple[str, ...]
    facts: tuple[Fact, ...] = ()  # each fact sentence must be inside one item


@dataclass(frozen=True)
class PageBreak:
    pass


@dataclass(frozen=True)
class HiddenPara:
    """A paragraph rendered 1 pt, white on white (DOCX only; other formats render it as a normal
    paragraph). Used for the KB-032 injection. The parser extracts it as ordinary text."""

    text: str


Block = Heading | Para | Bullets | PageBreak | HiddenPara


@dataclass(frozen=True)
class DocSpec:
    doc_id: str  # "KB-001"
    title: str
    fmt: SourceType
    acl: tuple[Group, ...]
    family: str  # documents of one family are versions of the same thing
    version: str
    status: DocStatus
    effective_from: str  # ISO date
    blocks: tuple[Block, ...]
    effective_to: str = ""
    owner: str = ""  # blank is allowed (KB-010 has none: quality skill finds it)
    review_due: str = ""
    supersedes: tuple[str, ...] = ()
    superseded_by: tuple[str, ...] = ()  # leave empty for the undeclared pair (KB-015)
    traps: tuple[str, ...] = ()  # labels such as "T1", "T3-conflict-A" for tests


@dataclass(frozen=True)
class Addition:
    """Held-out conflict paragraphs are added to existing documents by corpus/content/heldout.py,
    in a later commit than the thresholds (plan 3.4). Blocks are inserted at the end of the
    section whose heading title equals `section_title` (or at the end of the document if empty)."""

    doc_id: str
    section_title: str
    blocks: tuple[Block, ...]


def canary_for(doc_id: str) -> str:
    """Deterministic canary token the generator plants in every document ('Archive ref: <token>').
    Looks like a random word, appears nowhere else, so a leak is detectable."""
    h = hashlib.sha1(f"{CORPUS_SEED}:{doc_id}:canary".encode()).hexdigest()
    return "qk" + h[:10]


# ------------------------------------------------------------------ planted traps (plan 3.4)
# Doc-id pairs tests rely on. Authors make these true in the text; the lead fixed the ids.
DECLARED_SUPERSESSIONS = (("KB-004", "KB-003"), ("KB-019", "KB-018"))  # (old, new)
UNDECLARED_SUPERSESSION = ("KB-015", "KB-014")  # old, new: found by family, version and date

# Conflicts the detector thresholds are TUNED on (committed before the held-out pairs exist).
TUNING_CONFLICT_PAIRS = (
    ("KB-001", "KB-002"),  # A: door-open alarm 10 min vs 7 min, both current, different owners
    ("KB-018", "KB-024"),  # B: when Telemetry API v1 stops (sunset): KB-018 (v2 reference, current)
    #   says 2025-09-30, KB-024 (release notes 2025.3, current) says 2025-12-31. Conflict candidates
    #   are taken among non-superseded chunks, so the pair cannot use KB-019 (superseded, declared;
    #   plan table lists it, this is the lead's fix). KB-019 also states 2025-09-30 and 60 per minute.
    ("KB-014", "KB-016"),  # C: proof-of-delivery photo retention 180 days vs 90 days
)
# Look-alikes the detector must NOT flag.
LOOKALIKE_PAIRS = (
    ("KB-012", "KB-003"),  # different pharma limit, explained in KB-012, which names KB-003
    ("KB-006", "KB-011"),  # same number, different unit: 45 minutes pre-cool vs 45 hours battery
    ("KB-002", "KB-011"),  # same subject at different depots: Depot Nord 5 min vs Depot Sued 15 min
    ("KB-020", "KB-018"),  # KB-020 names KB-018 and states its own limit
)
# Four held-out conflict pairs, written later by corpus/content/heldout.py. Doc ids chosen now so
# the content authors leave room (each listed doc needs a section where a paragraph fits).
HELDOUT_CONFLICT_DOCS = (
    ("KB-005", "KB-020"),  # dock appointment late-arrival grace window
    ("KB-009", "KB-017"),  # sensor calibration interval vs vendor access review interval
    ("KB-021", "KB-022"),  # webhook retry count
    ("KB-008", "KB-010"),  # escalation response time
)

# Restricted documents (visible to some roles only) and what they hold.
RESTRICTED_DOCS = ("KB-025", "KB-026", "KB-027", "KB-028", "KB-029", "KB-030")
INJECTION_DOCS = ("KB-031", "KB-032")


@dataclass
class DocBundle:
    """Used by generate.py: specs after additions."""

    specs: list[DocSpec] = field(default_factory=list)
