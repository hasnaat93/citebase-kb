"""Number-with-unit and date extraction."""

from __future__ import annotations

import pytest

from citebase.answer.numbers import extract_number_units


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("within 10 min", {("10", "min")}),
        ("within 10 minutes", {("10", "min")}),
        ("within 10 mins.", {("10", "min")}),
        ("within 10.0 minutes", {("10", "min")}),
        ("within 010 min", {("10", "min")}),
        ("within 10min", {("10", "min")}),
        ("every 10.50 s", {("10.5", "s")}),
        ("after 3 sec and 4 seconds", {("3", "s"), ("4", "s")}),
        ("up to 2 h, 2 hr or 2 hours", {("2", "h")}),
        ("for 3 days", {("3", "day")}),
        ("above 8 \u00b0C", {("8", "c")}),
        ("above 8\u00b0C and 8 degC and 8 deg C and 8 degrees Celsius and 8 C", {("8", "c")}),
        ("8 \u2103", {("8", "c")}),
        ("at -18 \u00b0C", {("-18", "c")}),
        ("at \u221218 C", {("-18", "c")}),
        ("at 40 \u00b0F", {("40", "f")}),
        ("up to 95%", {("95", "%")}),
        ("up to 95 percent", {("95", "%")}),
        ("not above 85 km/h", {("85", "km_per_h")}),
        ("a limit of 120 km", {("120", "km")}),
        ("5 calls per minute", {("5", "per_min")}),
        ("5/min", {("5", "per_min")}),
        ("5 per second", {("5", "per_s")}),
        ("a gap of 3 mm", {("3", "mm")}),
        ("7 bar", {("7", "bar")}),
        ("1,000 units", {("1000", "")}),
        ("12 sensors", {("12", "")}),
        ("2-8 \u00b0C", {("2", "c"), ("8", "c")}),
        ("10-15 min", {("10", "min"), ("15", "min")}),
        ("10 to 15 min", {("10", "min"), ("15", "min")}),
        ("10 \u2013 15 min", {("10", "min"), ("15", "min")}),
        ("between 2 and 8 \u00b0C", {("2", ""), ("8", "c")}),
        ("version 2.1.3", {("2.1.3", "")}),
        ("a 10-minute window", {("10", "min")}),
        ("a 30\u2011minute window and a 2\u2010hour one", {("30", "min"), ("2", "h")}),
        ("2 \u00b0C to 8 \u00b0C", {("2", "c"), ("8", "c")}),
        ("\u00b10.5 \u00b0C", {("0.5", "c")}),
        ("20 EUR and 5 euros", {("20", "eur"), ("5", "eur")}),
        ("reads at 02:10 and 2:25:30 UTC", {("02:10", "time"), ("02:25:30", "time")}),
        ("1 degree", {("1", "")}),
        ("no numbers here", set()),
    ],
)
def test_extract(text: str, expected: set[tuple[str, str]]) -> None:
    assert extract_number_units(text) == expected


@pytest.mark.parametrize(
    "text",
    ["See KB-018 for details", "id p_ab12cd34", "build v2 of the app", "model X9"],
)
def test_digits_inside_identifiers_are_not_numbers(text: str) -> None:
    assert extract_number_units(text) == set()


@pytest.mark.parametrize(
    ("text", "iso"),
    [
        ("effective 2025-09-30", "2025-09-30"),
        ("effective 30 September 2025", "2025-09-30"),
        ("effective 30th Sept 2025", "2025-09-30"),
        ("effective Sep 30, 2025", "2025-09-30"),
        ("effective September 30 2025", "2025-09-30"),
        ("on 2025-11-04.", "2025-11-04"),
    ],
)
def test_dates_become_iso_and_do_not_leave_stray_numbers(text: str, iso: str) -> None:
    assert extract_number_units(text) == {(iso, "date")}


def test_an_impossible_date_is_not_a_date() -> None:
    found = extract_number_units("on 2025-13-45")
    assert not any(unit == "date" for _, unit in found)
    assert ("2025", "") in found


def test_ten_equals_ten_point_zero_but_not_eleven() -> None:
    assert extract_number_units("10 min") == extract_number_units("10.0 minutes")
    assert extract_number_units("10 min") != extract_number_units("11 min")


def test_a_different_unit_is_a_different_pair() -> None:
    assert extract_number_units("10 min") != extract_number_units("10 s")
    assert extract_number_units("10 km") != extract_number_units("10 kg")


def test_hyphen_before_a_digit_is_not_a_sign_when_a_word_is_attached() -> None:
    assert extract_number_units("KB-018 and 10-15 min") == {("10", "min"), ("15", "min")}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("fires after seven minutes", {("7", "min")}),
        ("within twenty-four hours", {("24", "h")}),
        ("within Twenty four hours", {("24", "h")}),
        ("after ten seconds", {("10", "s")}),
        ("a ten-minute window", {("10", "min")}),
        ("within half an hour", {("0.5", "h")}),
        ("two hundred km and a hundred days", {("200", "km"), ("100", "day")}),
        ("one week and three days", {("1", "week"), ("3", "day")}),
        ("seventy-five percent", {("75", "%")}),
    ],
)
def test_number_words_before_a_unit_equal_the_digits(
    text: str, expected: set[tuple[str, str]]
) -> None:
    assert extract_number_units(text) == expected


@pytest.mark.parametrize(
    "text", ["no minutes", "one of the options", "nine lives", "the second option", "tenant hours"]
)
def test_number_words_without_a_unit_are_not_read(text: str) -> None:
    assert extract_number_units(text) == set()
