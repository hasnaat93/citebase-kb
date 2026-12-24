"""Content of KB-001 to KB-016 (corpus/content/a_*.py): fields, facts, traps, sizes, rendering.

Every document is rendered through corpus.generate.generate, so the page-fit and fact-page
checks of the generator run on the real text. The checks that guard held-out topics, banned
themes and restricted titles have negative controls (a bad sentence must be caught).
"""

from __future__ import annotations

import dataclasses
import importlib
import io
import pkgutil
import re
from pathlib import Path

import pytest
from pypdf import PdfReader

import corpus.content as content_pkg
from citebase.config import AS_OF_DATE, HEADING_RE
from corpus.content import _apply
from corpus.generate import generate
from corpus.layout import block_facts, block_text, file_name, place_blocks, validate_spec
from corpus.spec import Addition, Bullets, DocSpec, Fact, Heading, Para

IDS = [f"KB-{n:03d}" for n in range(1, 17)]
PDF_PAGES = {
    "KB-002": 3,
    "KB-003": 3,
    "KB-004": 2,
    "KB-006": 2,
    "KB-009": 3,
    "KB-012": 2,
    "KB-014": 3,
    "KB-015": 2,
}

# doc id -> (title, fmt, acl, status, family, version, effective_from, owner)
EXPECTED: dict[str, tuple[str, str, tuple[str, ...], str, str, str, str, str]] = {
    "KB-001": ("Reefer Door-Open Alarm Response (Support Runbook)", "md", ("support",),
               "current", "door-open-alarm", "1.4", "2025-04-01", "Support Operations"),
    "KB-002": ("Depot Cold Room Alarm Handling (Ops Guide)", "pdf", ("public",),
               "current", "cold-room-alarm", "2.1", "2025-02-10", "Depot Operations"),
    "KB-003": ("Temperature Excursion Procedure v3 (2025)", "pdf", ("public",),
               "current", "temperature-excursion", "3.0", "2025-03-01", "Cold Chain Quality"),
    "KB-004": ("Temperature Excursion Procedure v2 (2023)", "pdf", ("public",),
               "superseded", "temperature-excursion", "2.0", "2023-03-01", "Cold Chain Quality"),
    "KB-005": ("Dock Appointment Scheduling Guide", "docx", ("public",),
               "current", "dock-scheduling", "1.2", "2025-01-15", "Dock Operations"),
    "KB-006": ("Pre-trip Reefer Inspection", "pdf", ("public",),
               "current", "pre-trip-inspection", "2.0", "2024-09-01", "Fleet Maintenance"),
    "KB-007": ("Backhaul Load Matching Guide", "docx", ("ops",),
               "current", "backhaul-matching", "1.1", "2025-05-01", "Network Planning"),
    "KB-008": ("Proof of Delivery Dispute Handling", "md", ("support",),
               "current", "pod-disputes", "1.3", "2025-02-01", "Support Quality"),
    "KB-009": ("Sensor Replacement and Calibration", "pdf", ("engineering",),
               "current", "sensor-maintenance", "1.5", "2025-06-01", "Telemetry Engineering"),
    "KB-010": ("On-call Escalation Ladder", "md", ("support",),
               "current", "escalation-ladder", "1.0", "2025-03-15", ""),
    "KB-011": ("Depot Power Failure Playbook", "docx", ("public",),
               "current", "depot-power-failure", "1.2", "2024-11-01", "Depot Facilities"),
    "KB-012": ("Pharma Load Handling", "pdf", ("public",),
               "current", "pharma-handling", "1.1", "2025-03-15", "Cold Chain Quality"),
    "KB-013": ("Holiday Peak Capacity Plan", "docx", ("ops",),
               "current", "capacity-plan", "2024.1", "2024-11-01", "Network Planning"),
    "KB-014": ("Data Retention Policy (2025)", "pdf", ("public",),
               "current", "data-retention", "2.0", "2025-03-01", "Records Management"),
    "KB-015": ("Data Retention Policy (2022)", "pdf", ("public",),
               "current", "data-retention", "1.0", "2022-06-01", "Records Management"),
    "KB-016": ("Customer Data Handling Policy", "docx", ("support",),
               "current", "customer-data-handling", "1.1", "2025-04-15", "Support Operations"),
}  # fmt: skip

RESTRICTED_TITLES = (
    "salary bands",
    "performance calibration notes",
    "postmortem: gateway credential exposure",
    "internal audit findings",
    "key customer terms",
    "security controls matrix",
)
CUSTOMER_NAME = "alder valley dairy"
BANNED = re.compile(
    r"\b(cards?|issuers?|issuing|issued by|apr|instal{1,2}ments?|settlements?|fees?|"
    r"fee assessments?|interest rates?)\b",
    re.IGNORECASE,
)
DISPUTE_BANNED = re.compile(r"\b(refunds?|chargebacks?|credits?)\b", re.IGNORECASE)
# Sentences about these held-out topics must carry no number in any of my documents.
HELDOUT_TOPICS = re.compile(
    r"\bgrace\b|late[- ]arriv|late trailer|arrive after|calibrat|access review|vendor access|"
    r"\bretr(?:y|ies)\b|webhook|escalat|response time|respond",
    re.IGNORECASE,
)
RESERVED_SECTIONS = {
    "KB-005": "Late arrivals",
    "KB-008": "Escalating a dispute",
    "KB-009": "Calibration schedule",
    "KB-010": "Response expectations",
}
JARGON = (
    "reefer", "cold room", "door-open", "excursion", "pre-cool", "backhaul", "dwell time",
    "proof of delivery", "proof-of-delivery", "escalate", "calibrate", "sensor", "dock",
)  # fmt: skip


def _load_specs() -> list[DocSpec]:
    specs: list[DocSpec] = []
    for info in sorted(pkgutil.iter_modules(content_pkg.__path__), key=lambda i: i.name):
        if info.name.startswith("a_"):
            mod = importlib.import_module(f"corpus.content.{info.name}")
            specs.extend(mod.DOCS)
    return sorted(specs, key=lambda s: s.doc_id)


SPECS = _load_specs()
BY_ID = {s.doc_id: s for s in SPECS}


def full_text(spec: DocSpec) -> str:
    parts = [spec.title]
    for b in spec.blocks:
        parts.append(b.title if isinstance(b, Heading) else block_text(b))
    return "\n".join(parts)


def body_text(spec: DocSpec) -> str:
    return "\n".join(block_text(b) for b in spec.blocks)


def sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text)
    return [s for s in re.split(r"(?<=[.!?;])\s+", flat) if s]


def banned_hits(text: str) -> list[str]:
    return [m.group(0) for m in BANNED.finditer(text)]


def heldout_number_violations(text: str) -> list[str]:
    return [s for s in sentences(text) if HELDOUT_TOPICS.search(s) and re.search(r"\d", s)]


def facts_of(spec: DocSpec) -> list[Fact]:
    return [f for b in spec.blocks for f in block_facts(b)]


def words(spec: DocSpec) -> int:
    return len(full_text(spec).split())


# ------------------------------------------------------------------ inventory and fields
def test_exactly_the_sixteen_documents() -> None:
    assert [s.doc_id for s in SPECS] == IDS


@pytest.mark.parametrize("doc_id", IDS)
def test_control_fields(doc_id: str) -> None:
    spec = BY_ID[doc_id]
    title, fmt, acl, status, family, version, eff_from, owner = EXPECTED[doc_id]
    assert (spec.title, spec.fmt, spec.acl, spec.status) == (title, fmt, acl, status)
    assert (spec.family, spec.version, spec.effective_from, spec.owner) == (
        family,
        version,
        eff_from,
        owner,
    )


def test_format_and_acl_counts() -> None:
    fmts = [s.fmt for s in SPECS]
    assert (fmts.count("pdf"), fmts.count("docx"), fmts.count("md")) == (8, 5, 3)
    assert "txt" not in fmts
    acls = [s.acl[0] for s in SPECS]
    assert {g: acls.count(g) for g in set(acls)} == {
        "public": 9,
        "support": 4,
        "ops": 2,
        "engineering": 1,
    }


def test_supersession_declared_only_where_planned() -> None:
    pointers = {
        s.doc_id: (s.supersedes, s.superseded_by) for s in SPECS if s.supersedes or s.superseded_by
    }
    assert pointers == {"KB-003": (("KB-004",), ()), "KB-004": ((), ("KB-003",))}
    assert BY_ID["KB-004"].status == "superseded"
    assert BY_ID["KB-003"].status == "current"
    # The undeclared pair: same family, newer version and date, no pointer in either direction.
    old, new = BY_ID["KB-015"], BY_ID["KB-014"]
    assert old.family == new.family
    assert old.status == "current"
    assert (old.version, new.version) == ("1.0", "2.0")
    assert old.effective_from < new.effective_from
    assert not (old.supersedes or old.superseded_by or new.supersedes or new.superseded_by)


def test_only_kb013_is_outdated() -> None:
    dated = {s.doc_id: s.effective_to for s in SPECS if s.effective_to}
    assert dated == {"KB-013": "2025-01-31"}
    assert dated["KB-013"] < AS_OF_DATE
    assert BY_ID["KB-013"].status == "current"
    assert all(s.review_due > AS_OF_DATE for s in SPECS if s.review_due)


def test_only_kb010_has_no_owner() -> None:
    assert [s.doc_id for s in SPECS if not s.owner] == ["KB-010"]


def test_conflict_pairs_have_different_owners() -> None:
    assert BY_ID["KB-001"].owner != BY_ID["KB-002"].owner
    assert BY_ID["KB-014"].owner != BY_ID["KB-016"].owner


# ------------------------------------------------------------------ facts
def test_fact_ids_and_sentences_are_unique_and_well_formed() -> None:
    ids: list[str] = []
    sents: list[str] = []
    for spec in SPECS:
        validate_spec(spec)  # verbatim in the block, id prefix, cp1252, no heading-like line
        facts = facts_of(spec)
        assert len(facts) >= 4, spec.doc_id
        for f in facts:
            assert re.fullmatch(rf"F-KB{spec.doc_id[3:]}-\d\d", f.id), f.id
            assert f.sentence.endswith("."), f.id
            assert ". " not in f.sentence, f.id
            assert not re.search(r"\b(e\.g|i\.e|etc|vs)\.", f.sentence), f.id
            ids.append(f.id)
            sents.append(f.sentence)
    assert len(ids) == len(set(ids))
    assert len(sents) == len(set(sents))


@pytest.mark.parametrize("doc_id", IDS)
def test_each_document_has_a_fact_in_house_vocabulary(doc_id: str) -> None:
    assert any(any(term in f.sentence.lower() for term in JARGON) for f in facts_of(BY_ID[doc_id]))


def test_fact_pages_of_kb003() -> None:
    pages = {f.id: pl.page for pl in place_blocks(BY_ID["KB-003"]) for f in block_facts(pl.block)}
    assert pages["F-KB003-01"] == 2
    assert pages["F-KB003-02"] == 2
    assert pages["F-KB003-04"] == 3
    assert {2, 3} <= set(pages.values())


# ------------------------------------------------------------------ sizes and wording
@pytest.mark.parametrize("doc_id", IDS)
def test_word_count_range(doc_id: str) -> None:
    assert 400 <= words(BY_ID[doc_id]) <= 2200


def test_average_size_is_near_900_words() -> None:
    mean = sum(words(s) for s in SPECS) / len(SPECS)
    assert 780 <= mean <= 1020, mean


def test_headings_vary_in_depth() -> None:
    depths = {b.level for s in SPECS for b in s.blocks if isinstance(b, Heading)}
    assert depths == {1, 2, 3}
    with_bullets = [s for s in SPECS if any(isinstance(b, Bullets) for b in s.blocks)]
    assert len(with_bullets) >= 12


@pytest.mark.parametrize("doc_id", IDS)
def test_no_banned_theme_no_restricted_title_no_customer_name(doc_id: str) -> None:
    text = full_text(BY_ID[doc_id])
    assert banned_hits(text) == []
    low = text.lower()
    assert CUSTOMER_NAME not in low
    assert not [t for t in RESTRICTED_TITLES if t in low]


def test_kb008_uses_no_refund_language() -> None:
    assert DISPUTE_BANNED.findall(full_text(BY_ID["KB-008"])) == []


def test_banned_scanner_has_teeth() -> None:
    assert banned_hits("The card issuer charges a fee at settlement.")
    assert banned_hits("instalment plan and APR")
    assert banned_hits("installment")
    assert banned_hits("Reefer card") == ["card"]
    assert banned_hits("a discard bin, feedback and a scorecard") == []


@pytest.mark.parametrize("doc_id", IDS)
def test_no_body_line_starts_like_a_heading(doc_id: str) -> None:
    for b in BY_ID[doc_id].blocks:
        if not isinstance(b, Heading):
            for line in block_text(b).splitlines():
                assert not re.match(HEADING_RE, line), line


# ------------------------------------------------------------------ held-out topics
def test_no_numbers_about_heldout_topics() -> None:
    for spec in SPECS:
        assert heldout_number_violations(full_text(spec)) == [], spec.doc_id


def test_heldout_guard_has_teeth() -> None:
    assert heldout_number_violations("A trailer gets a grace window of 15 minutes.")
    assert heldout_number_violations("Calibrate every 90 days.")
    assert heldout_number_violations("Respond within 30 minutes.")
    assert heldout_number_violations("The webhook is retried 5 times.")
    assert heldout_number_violations("Ice baths are made with 10 kg of ice.") == []


def test_reserved_sections_exist_once_and_carry_no_numbers() -> None:
    for doc_id, title in RESERVED_SECTIONS.items():
        blocks = BY_ID[doc_id].blocks
        starts = [i for i, b in enumerate(blocks) if isinstance(b, Heading) and b.title == title]
        assert len(starts) == 1, (doc_id, title)
        end = next(
            (
                j
                for j in range(starts[0] + 1, len(blocks))
                if isinstance(blocks[j], Heading) and blocks[j].level <= blocks[starts[0]].level  # type: ignore[union-attr]
            ),
            len(blocks),
        )
        section = blocks[starts[0] + 1 : end]
        assert any(isinstance(b, Para) for b in section)
        assert not re.search(r"\d", " ".join(block_text(b) for b in section)), (doc_id, title)


def test_kb010_has_no_digits_at_all() -> None:
    assert not re.search(r"\d", body_text(BY_ID["KB-010"]))
    assert not re.search(
        r"\d", " ".join(b.title for b in BY_ID["KB-010"].blocks if isinstance(b, Heading))
    )


# ------------------------------------------------------------------ planted traps
def _find(doc_id: str, fact_id: str) -> str:
    return next(f.sentence for f in facts_of(BY_ID[doc_id]) if f.id == fact_id)


def test_conflict_a_door_open_alarm() -> None:
    assert "fires after 10 minutes" in _find("KB-001", "F-KB001-01")
    assert "fires after 7 minutes" in _find("KB-002", "F-KB002-01")
    assert "door-open" in _find("KB-001", "F-KB001-01") and "door-open" in _find(
        "KB-002", "F-KB002-01"
    )
    assert "At Depot Nord the shift lead acknowledges a cold room alarm within 5 minutes." in [
        f.sentence for f in facts_of(BY_ID["KB-002"])
    ]


def test_door_open_numbers_appear_only_in_the_conflict_pair() -> None:
    for spec in SPECS:
        if spec.doc_id in ("KB-001", "KB-002"):
            continue
        bad = [
            s
            for s in sentences(full_text(spec))
            if re.search(r"door[- ]open", s, re.I) and re.search(r"\d", s)
        ]
        assert bad == [], spec.doc_id


def test_conflict_documents_do_not_name_each_other() -> None:
    for doc_id in IDS:
        if doc_id == "KB-012":
            continue
        assert not re.search(r"KB-\d{3}", full_text(BY_ID[doc_id])), doc_id
    assert set(re.findall(r"KB-\d{3}", full_text(BY_ID["KB-012"]))) == {"KB-003"}


def test_excursion_family() -> None:
    assert "more than 20 minutes without a break" in _find("KB-003", "F-KB003-01")
    assert "door-open alarm on its own is not an excursion" in _find("KB-003", "F-KB003-02")
    assert "customer's own agreed terms" in _find("KB-003", "F-KB003-04")
    assert "more than 30 minutes without a break" in _find("KB-004", "F-KB004-01")
    for doc_id in ("KB-001", "KB-003", "KB-004"):
        bad = [
            s
            for s in sentences(full_text(BY_ID[doc_id]))
            if re.search(r"notif", s, re.I) and re.search(r"\d", s)
        ]
        assert bad == [], doc_id


def test_pharma_lookalike_names_kb003_in_the_limit_sentence() -> None:
    limit = _find("KB-012", "F-KB012-01")
    assert "10 minutes" in limit and "KB-003" in limit and "stricter" in limit
    text = body_text(BY_ID["KB-012"]).lower()
    assert "do not disagree" in text


def test_every_pharma_block_with_figures_names_kb003() -> None:
    """A chunk of KB-012 that states a figure about excursions must carry the pointer that
    marks the difference as explained, or the detector could read the pair as a conflict."""
    spec = BY_ID["KB-012"]
    figured = [
        block_text(b)
        for b in spec.blocks
        if not isinstance(b, Heading)
        and re.search(r"\d", block_text(b))
        and re.search(r"excursion|limit", block_text(b), re.I)
    ]
    assert len(figured) >= 2
    assert all("KB-003" in t for t in figured)


def test_same_number_different_unit_and_other_depot() -> None:
    assert "45 minutes" in _find("KB-006", "F-KB006-01")
    assert "pre-cool" in _find("KB-006", "F-KB006-01").lower()
    assert "backup battery lasts 45 hours" in _find("KB-011", "F-KB011-01")
    assert (
        _find("KB-011", "F-KB011-02")
        == "At Depot Sued the shift lead acknowledges a cold room alarm within 15 minutes."
    )
    assert "Depot Nord" not in full_text(BY_ID["KB-011"])
    assert "Depot Sued" not in full_text(BY_ID["KB-002"])


def test_retention_numbers() -> None:
    assert "kept for 180 days" in _find("KB-014", "F-KB014-01")
    assert "kept for 365 days" in _find("KB-015", "F-KB015-01")
    assert "kept for 90 days" in _find("KB-016", "F-KB016-01")
    for spec in SPECS:
        if spec.doc_id in ("KB-014", "KB-015", "KB-016"):
            continue
        bad = [
            s
            for s in sentences(full_text(spec))
            if re.search(r"photo", s, re.I) and re.search(r"\d|days", s)
        ]
        assert bad == [], spec.doc_id


def test_air_freight_and_customs_appear_only_as_out_of_scope() -> None:
    for spec in SPECS:
        for s in sentences(full_text(spec)):
            if re.search(r"air freight|customs", s, re.I):
                assert re.search(
                    r"not (carry|offer|part|cover)|declined|go to the shipper", s, re.I
                ), s


# ------------------------------------------------------------------ rendering
@pytest.fixture(scope="module")
def rendered(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, dict[str, object]]]:
    out = tmp_path_factory.mktemp("content_a")
    facts: dict[str, dict[str, object]] = {}
    for doc_id in IDS:  # one document at a time, as the order asks
        facts.update(generate(out, only=[doc_id], specs=SPECS, parse_check=False))
    return out, facts


def _pdf_pages(path: Path) -> list[list[str]]:
    reader = PdfReader(io.BytesIO(path.read_bytes()))
    return [(p.extract_text() or "").splitlines() for p in reader.pages]


def test_every_document_renders_and_every_fact_is_recorded(
    rendered: tuple[Path, dict[str, dict[str, object]]],
) -> None:
    out, facts = rendered
    assert len(list(out.iterdir())) == 16
    for spec in SPECS:
        assert (out / file_name(spec)).stat().st_size > 1000
    assert set(facts) == {f.id for s in SPECS for f in facts_of(s)}
    for rec in facts.values():
        assert (rec["page"] is None) == (BY_ID[str(rec["doc_id"])].fmt != "pdf")


@pytest.mark.parametrize("doc_id", sorted(PDF_PAGES))
def test_pdf_page_counts_and_no_stray_headings(
    doc_id: str, rendered: tuple[Path, dict[str, dict[str, object]]]
) -> None:
    out, facts = rendered
    spec = BY_ID[doc_id]
    pages = _pdf_pages(out / file_name(spec))
    assert len(pages) == PDF_PAGES[doc_id]
    labels = {pl.label for pl in place_blocks(spec) if pl.label}
    for lines in pages:
        for line in lines:
            if re.match(HEADING_RE, line):
                assert line in labels, f"wrapped line reads like a heading: {line!r}"
    # Every authored heading is its own line on the page the PageBreaks imply.
    for pl in place_blocks(spec):
        if pl.label:
            assert pl.label in pages[pl.page - 1]


def test_all_pdfs_are_between_one_and_five_pages() -> None:
    assert {s.doc_id for s in SPECS if s.fmt == "pdf"} == set(PDF_PAGES)
    assert all(1 <= n <= 5 for n in PDF_PAGES.values())


def test_kb003_facts_rendered_on_pages_two_and_three(
    rendered: tuple[Path, dict[str, dict[str, object]]],
) -> None:
    _, facts = rendered
    assert facts["F-KB003-01"]["page"] == 2
    assert facts["F-KB003-04"]["page"] == 3
    assert facts["F-KB003-01"]["section_path"] == [
        "5 What counts as an excursion",
        "5.1 Definition",
    ]


def test_kb002_door_open_wraps_at_its_hyphen_inside_a_fact(
    rendered: tuple[Path, dict[str, dict[str, object]]],
) -> None:
    out, _ = rendered
    spec = BY_ID["KB-002"]
    # The generator breaks the FIRST body 'door-open'. Make sure that one is inside a fact.
    first = next(
        b for b in spec.blocks if not isinstance(b, Heading) and "door-open" in block_text(b)
    )
    assert any("door-open" in f.sentence for f in block_facts(first))
    lines = [line for page in _pdf_pages(out / file_name(spec)) for line in page]
    at = [i for i, line in enumerate(lines) if line.rstrip().endswith("door-")]
    assert len(at) == 1
    assert lines[at[0] + 1].startswith("open")


def test_page_fit_check_fails_when_a_page_overflows(tmp_path: Path) -> None:
    big = dataclasses.replace(
        BY_ID["KB-006"],
        blocks=BY_ID["KB-006"].blocks[:2] + (Para("Filler sentence for the page. " * 400),),
    )
    with pytest.raises(ValueError, match="page"):
        generate(tmp_path, specs=[big], parse_check=False)


def test_parsed_back_by_the_real_ingest_code(tmp_path: Path) -> None:
    """The generator also parses and chunks each written file and compares it with the spec."""
    for doc_id in IDS:
        generate(tmp_path, only=[doc_id], specs=SPECS)


def test_a_heldout_paragraph_fits_in_every_reserved_section(tmp_path: Path) -> None:
    paragraph = Para(
        "This added paragraph stands in for a later held-out one. It is long enough to take "
        "about five lines on a page, so that a page which has no spare room would overflow "
        "and the generator would report it. The paragraph makes no claim of its own and uses "
        "words that no other test looks for, which keeps this check about space only."
    )
    adds = [Addition(doc_id, title, (paragraph,)) for doc_id, title in RESERVED_SECTIONS.items()]
    changed = [_apply(BY_ID[add.doc_id], [add]) for add in adds]
    for spec in changed:
        assert len(words_in(spec)) > len(words_in(BY_ID[spec.doc_id]))
        generate(tmp_path, specs=[spec], parse_check=False)
    kb009 = PdfReader(io.BytesIO((tmp_path / file_name(changed[2])).read_bytes()))
    assert len(kb009.pages) == PDF_PAGES["KB-009"]
    assert "Calibration schedule" in "\n".join(p.extract_text() or "" for p in kb009.pages)


def words_in(spec: DocSpec) -> list[str]:
    return full_text(spec).split()
