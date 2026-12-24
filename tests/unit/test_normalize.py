"""Reduced-stream normaliser (plan 3.6, AC9)."""

from __future__ import annotations

import pytest

from citebase.answer.normalize import find_quote, reduce_text


def test_reduce_keeps_letters_and_digits_only() -> None:
    reduced = reduce_text("Door-\nOpen: 10 min!")
    assert reduced.stream == "dooropen10min"


def test_offsets_point_at_the_original_characters() -> None:
    text = "Door-\nOpen: 10 min!"
    reduced = reduce_text(text)
    assert len(reduced.offsets) == len(reduced.stream)
    for char, at in zip(reduced.stream, reduced.offsets, strict=True):
        assert text[at].casefold() == char
    assert reduced.offsets == sorted(reduced.offsets)


def test_expanding_characters_share_one_offset() -> None:
    reduced = reduce_text("a\ufb01b \u00dfx")  # a, fi ligature, b, space, sharp s, x
    assert reduced.stream == "afibssx"
    assert reduced.offsets == [0, 1, 1, 2, 4, 4, 5]


def test_composed_and_decomposed_accents_reduce_the_same() -> None:
    assert reduce_text("caf\u00e9").stream == reduce_text("cafe\u0301").stream == "caf\u00e9"


def test_wrapped_hyphen_matches_the_quote_with_the_hyphen() -> None:
    passage = "Check that the door-\nopen alarm clears before leaving."
    match = find_quote("door-open alarm clears", passage, "p_00000001")
    assert match.found and not match.exact
    assert match.passage_id == "p_00000001"
    assert match.span is not None
    assert passage[match.span.start : match.span.end] == "door-\nopen alarm clears"


def test_exact_quote_is_reported_as_exact_with_its_span() -> None:
    passage = "Intro. Restart within 10 min of the alarm."
    match = find_quote("Restart within 10 min", passage)
    assert match.found and match.exact
    assert match.span is not None
    assert (match.span.start, match.span.end) == (7, 28)
    assert match.passage_id is None


def test_case_difference_is_normalised_and_span_is_in_original_offsets() -> None:
    passage = "Intro. Restart within 10 min of the alarm."
    match = find_quote("RESTART WITHIN 10 MIN", passage)
    assert match.found and not match.exact
    assert match.span is not None
    assert passage[match.span.start : match.span.end] == "Restart within 10 min"


def test_raw_soft_hyphen_inside_a_word() -> None:
    passage = "Replace the door gas\u00adket when a gap is visible."
    match = find_quote("Replace the door gasket when a gap", passage)
    assert match.found and not match.exact
    assert match.span is not None
    assert passage[match.span.start : match.span.end] == "Replace the door gas\u00adket when a gap"


def test_soft_hyphen_in_the_quote_matches_a_clean_passage() -> None:
    assert find_quote("the door gas\u00adket when", "Replace the door gasket when a gap").found


def test_smart_quotes_and_straight_quotes_match() -> None:
    passage = "Do not enter the \u201ccold gate\u201d until the curtain closes."
    assert find_quote('the "cold gate" until the curtain', passage).found
    assert find_quote("the \u2018cold gate\u2019 until", passage).found


def test_en_and_em_dashes_match_a_plain_hyphen() -> None:
    passage = "Cold store \u2014 gate A \u2013 closes at night."
    assert find_quote("Cold store - gate A - closes at night", passage).found


def test_boundary_case_is_a_documented_cost_of_the_reduced_stream() -> None:
    """'1 0 min' is found inside '10 min' because spaces are removed. Containment lives in
    the checker: the minimum quote length and the number check (see test_checker.py)."""
    assert find_quote("1 0 min", "Restart within 10 min of the alarm.").found
    assert reduce_text("1 0 min").stream == reduce_text("10 min").stream


@pytest.mark.parametrize("quote", ["", "   ", "... --- ...", "\u00ad\u00ad"])
def test_a_quote_without_letters_or_digits_is_never_found(quote: str) -> None:
    match = find_quote(quote, "Any passage text at all.")
    assert not match.found and match.span is None and not match.exact


def test_a_different_word_is_not_found() -> None:
    match = find_quote("Restart within 12 min of the alarm", "Restart within 10 min of the alarm.")
    assert not match.found
    assert match.span is None


def test_span_keeps_the_accent_of_the_last_letter() -> None:
    passage = "Open the cafe\u0301 door"
    match = find_quote("the caf\u00e9", passage)
    assert match.found and match.span is not None
    assert passage[match.span.start : match.span.end] == "the cafe\u0301"
