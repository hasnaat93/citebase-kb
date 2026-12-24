"""Control block parsing: valid blocks, and every rule that must reject a bad one."""

from __future__ import annotations

from datetime import date

import pytest

from citebase.config import CONTROL_KEYS
from citebase.ingest.control_block import pairs_from_lines, parse_control_pairs


def _pairs(**overrides: str) -> dict[str, str]:
    base = {
        "Doc ID": "KB-007",
        "Title": "Backhaul Load Matching Guide",
        "Family": "backhaul",
        "Version": "2",
        "Status": "current",
        "Effective from": "2025-03-01",
        "Effective to": "",
        "Owner": "Network Planning",
        "Review due": "2026-03-01",
        "Supersedes": "",
        "Superseded by": "",
        "Access groups": "ops",
    }
    for key, value in overrides.items():
        base[key.replace("_", " ")] = value
    return base


def test_valid_block_round_trips_every_field() -> None:
    block = parse_control_pairs(
        _pairs(
            Supersedes="KB-003, KB-004",
            Access_groups="public, support",
            Effective_to="2026-12-31",
        ),
        "pdf",
    )
    assert block.doc_id == "KB-007"
    assert block.title == "Backhaul Load Matching Guide"
    assert block.family == "backhaul"
    assert block.version == "2"
    assert block.status == "current"
    assert block.effective_from == date(2025, 3, 1)
    assert block.effective_to == date(2026, 12, 31)
    assert block.owner == "Network Planning"
    assert block.review_due == date(2026, 3, 1)
    assert block.supersedes == ("KB-003", "KB-004")
    assert block.superseded_by == ()
    assert block.access_groups == ("public", "support")


def test_blank_optional_fields_are_allowed() -> None:
    block = parse_control_pairs(_pairs(Owner="", Review_due="", Effective_from=""), "md")
    assert block.owner == ""
    assert block.review_due is None
    assert block.effective_from is None


def test_title_may_contain_a_colon() -> None:
    block = parse_control_pairs(_pairs(Title="Postmortem: Gateway Credential Exposure"), "docx")
    assert block.title == "Postmortem: Gateway Credential Exposure"


@pytest.mark.parametrize("key", CONTROL_KEYS)
def test_missing_key_is_rejected_and_named(key: str) -> None:
    pairs = _pairs()
    del pairs[key]
    with pytest.raises(ValueError, match=f"missing: {key}"):
        parse_control_pairs(pairs, "txt")


def test_unknown_key_is_rejected() -> None:
    pairs = _pairs()
    pairs["Classification"] = "secret"
    with pytest.raises(ValueError, match="unknown keys: Classification"):
        parse_control_pairs(pairs, "txt")


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"Doc ID": "KB-7"}, "'Doc ID' must look like KB-001"),
        ({"Doc ID": "kb-007"}, "'Doc ID' must look like KB-001"),
        ({"Title": ""}, "'Title' must not be empty"),
        ({"Family": ""}, "'Family' must not be empty"),
        ({"Version": ""}, "'Version' must not be empty"),
        ({"Status": "live"}, "'Status' must be one of current, superseded, draft"),
        ({"Status": "Current"}, "'Status' must be one of"),
        ({"Effective_from": "2025/03/01"}, "'Effective from' must be a date like 2025-01-31"),
        ({"Effective_from": "20250301"}, "'Effective from' must be a date like"),
        ({"Effective_from": "1 March 2025"}, "'Effective from' must be a date like"),
        ({"Review_due": "2026-13-01"}, "'Review due' is not a real date"),
        ({"Effective_to": "2026-02-30"}, "'Effective to' is not a real date"),
        ({"Effective_to": "2025-02-28"}, "'Effective to' is before 'Effective from'"),
        ({"Supersedes": "KB-003,,KB-004"}, "'Supersedes' has an empty item"),
        ({"Supersedes": "KB-003, KB-003"}, "'Supersedes' lists an item twice"),
        ({"Supersedes": "KB-3"}, "'Supersedes' has a bad document id 'KB-3'"),
        ({"Superseded_by": "KB-007"}, "'Superseded by' names the document itself"),
        ({"Access_groups": ""}, "'Access groups' must name at least one group"),
        ({"Access_groups": "ops, finance"}, "unknown access group 'finance'"),
        ({"Access_groups": "ops,"}, "'Access groups' has an empty item"),
        ({"Access_groups": "Ops"}, "unknown access group 'Ops'"),
    ],
)
def test_bad_values_give_plain_messages(overrides: dict[str, str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_control_pairs(_pairs(**overrides), "pdf")


def test_error_message_names_the_document_and_format() -> None:
    with pytest.raises(ValueError) as info:
        parse_control_pairs(_pairs(Status="live"), "docx")
    assert "KB-007 (docx)" in str(info.value)


def _lines(pairs: dict[str, str]) -> list[str]:
    return [f"{key}: {pairs[key]}".rstrip() for key in CONTROL_KEYS]


def test_pairs_from_lines_reads_keys_in_order_with_empty_values() -> None:
    pairs = pairs_from_lines(_lines(_pairs(Title="Postmortem: Gateway")), "pdf")
    assert pairs["Title"] == "Postmortem: Gateway"
    assert pairs["Effective to"] == ""
    assert list(pairs) == list(CONTROL_KEYS)
    assert parse_control_pairs(pairs, "pdf").doc_id == "KB-007"


def test_pairs_from_lines_rejects_wrong_order_short_and_long_blocks() -> None:
    lines = _lines(_pairs())
    swapped = [lines[1], lines[0], *lines[2:]]
    with pytest.raises(ValueError, match="expected 'Doc ID:' as entry 1"):
        pairs_from_lines(swapped, "txt")
    with pytest.raises(ValueError, match="ends before 'Access groups'"):
        pairs_from_lines(lines[:-1], "txt")
    with pytest.raises(ValueError, match="more than 12 entries"):
        pairs_from_lines([*lines, "Extra: 1"], "txt")
