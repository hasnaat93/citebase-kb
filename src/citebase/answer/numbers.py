"""Number-with-unit and date extraction.

Used by the checker and by ingest.relations, so it stays pure and
dependency-free (standard library only).

A result is a set of normalised `(number, unit)` pairs:

* digits are compared as digits: '10', '10.0' and '010' are all '10'; '1,000' is '1000';
  a minus sign (hyphen-minus or U+2212) counts only when no word or digit is glued to it, so
  '10-15 min' is two positive numbers and 'KB-018' holds no number at all;
* units are normalised: min (min, mins, minute, minutes), s (sec, second), h (hr, hour), day,
  week, month, year, ms, km, kg, mb, gb, mm, cm, bar, psi, kpa, mph, kw, kwh, l, t, eur,
  '%' (also 'percent'), 'c' and 'f' (degree sign C, degC, deg C, degrees Celsius, a bare
  capital C), 'per_min' ('5/min', '5 calls per minute'), 'km_per_h', and so on; a number
  followed by any other word has unit '' (bare);
* dates, in ISO form ('2025-09-30') or written out ('30 September 2025', 'Sep 30, 2025'),
  become ('2025-09-30', 'date');
* a clock time ('02:10', '2:10:30') becomes ('02:10', 'time'); a time zone name is ignored;
* a number may be joined to its unit by a hyphen ('10-minute window' is ('10', 'min'));
* a dotted version such as '2.1.3' is kept as literal text with unit '' (it is not a
  quantity), and digits inside identifiers (KB-018, p_ab12cd34, v2) are not read at all.

* a number written as words is read only when a unit follows it ('seven minutes',
  'twenty-four hours', 'two hundred km', 'half an hour' = 0.5 h, 'ten-minute window'): it
  becomes the same pair as the digits. A bare number word ('one of the options') is not read.

A range such as '2-8 C' gives ('2', 'c') and ('8', 'c'): the unit after the range is shared by
both ends.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from unicodedata import normalize

NumUnit = tuple[str, str]  # (normalised number, normalised unit); unit '' when bare

_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
_MONTH_ABBR = {m[:3]: n for m, n in _MONTHS.items()} | {"sept": 9}
_MONTH_RE = "|".join(sorted([*_MONTHS, *_MONTH_ABBR], key=len, reverse=True))

_ISO_DATE = re.compile(r"(?<![\w-])(\d{4})-(\d{2})-(\d{2})(?![\w-])")
_DMY_DATE = re.compile(
    rf"(?<!\w)(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_RE})\.?,?\s+(\d{{4}})(?!\w)", re.IGNORECASE
)
_MDY_DATE = re.compile(
    rf"(?<!\w)({_MONTH_RE})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})(?!\w)", re.IGNORECASE
)

_TIME = re.compile(r"(?<![\w:.])([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?![\w:])")

_TIME_UNITS: dict[str, str] = {
    "milliseconds": "ms",
    "millisecond": "ms",
    "ms": "ms",
    "minutes": "min",
    "minute": "min",
    "mins": "min",
    "min": "min",
    "seconds": "s",
    "second": "s",
    "secs": "s",
    "sec": "s",
    "s": "s",
    "hours": "h",
    "hour": "h",
    "hrs": "h",
    "hr": "h",
    "h": "h",
    "days": "day",
    "day": "day",
    "weeks": "week",
    "week": "week",
    "months": "month",
    "month": "month",
    "years": "year",
    "year": "year",
}
_OTHER_UNITS: dict[str, str] = {
    "kilometres": "km",
    "kilometers": "km",
    "kilometre": "km",
    "kilometer": "km",
    "km": "km",
    "kilograms": "kg",
    "kilogram": "kg",
    "kg": "kg",
    "mb": "mb",
    "gb": "gb",
    "millimetres": "mm",
    "millimeters": "mm",
    "millimetre": "mm",
    "millimeter": "mm",
    "mm": "mm",
    "cm": "cm",
    "bar": "bar",
    "psi": "psi",
    "kpa": "kpa",
    "mph": "mph",
    "kwh": "kwh",
    "kw": "kw",
    "litres": "l",
    "litre": "l",
    "liters": "l",
    "liter": "l",
    "tonnes": "t",
    "tonne": "t",
    "euros": "eur",
    "euro": "eur",
    "eur": "eur",
    "percent": "%",
}


def _alternation(words: list[str]) -> str:
    return "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))


_TIME_WORD = _alternation(list(_TIME_UNITS))
_UNIT_WORD = _alternation([*_TIME_UNITS, *_OTHER_UNITS])
_PER_CLAUSE = rf"(?:/|\bper\b)\s*(?P<base>{_TIME_WORD})(?![A-Za-z])"

_ONES = {
    w: i
    for i, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen".split()
    )
}
_TENS = {
    w: 10 * i
    for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2)
}
_WORD_UNIT = _alternation([w for w in [*_TIME_UNITS, *_OTHER_UNITS] if len(w) > 1])
_NUMBER_WORD = (
    rf"(?:(?:{_alternation(list(_ONES))}) hundred|(?:{_alternation(list(_TENS))})(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?"
    rf"|{_alternation(list(_ONES))}|hundred)"
)
_WORDS_BEFORE_UNIT = re.compile(
    rf"(?<![\w-])(?P<words>{_NUMBER_WORD}|half an?)(?P<sep>[\s-]+)(?P<unit>{_WORD_UNIT})(?![A-Za-z])",
    re.IGNORECASE,
)


def _words_to_digits(words: str) -> str | None:
    parts = words.lower().replace("-", " ").split()
    if parts[0] == "half":
        return "0.5"
    if parts == ["hundred"]:
        return "100"
    total = 0
    for part in parts:
        if part == "hundred":
            total *= 100
        elif part in _TENS:
            total += _TENS[part]
        elif part in _ONES:
            total += _ONES[part]
        else:
            return None
    return str(total)


def _read_number_words(text: str) -> str:
    """'seven minutes' -> '7 minutes', 'half an hour' -> '0.5 hour' (only before a unit)."""

    def swap(m: re.Match[str]) -> str:
        digits = _words_to_digits(m.group("words"))
        if digits is None:
            return m.group(0)
        return f"{digits}{m.group('sep')}{m.group('unit')}"

    return _WORDS_BEFORE_UNIT.sub(swap, text)


_DASHES = r"\-\u2010-\u2015"  # hyphen-minus and the Unicode hyphens and dashes
_UNIT = re.compile(
    rf"[\s{_DASHES}]*(?:"
    r"(?:\u00b0\s?|deg(?:rees?)?\s*)(?P<tdeg>[CF]|celsius|fahrenheit)(?![A-Za-z])"
    r"|(?P<tbare>(?-i:C))(?![A-Za-z])"
    rf"|(?P<word>{_UNIT_WORD})(?![A-Za-z])"
    r"|(?P<pct>%)"
    r")",
    re.IGNORECASE,
)
_PER = re.compile(rf"\s*{_PER_CLAUSE}", re.IGNORECASE)
_FILLER_PER = re.compile(rf"\s+(?:[A-Za-z]+\s+){{0,2}}?{_PER_CLAUSE}", re.IGNORECASE)

_NUM_BODY = r"\d+(?:,\d{3})*(?:\.\d+)*"
_NUMBER = re.compile(
    r"(?P<sign>(?<![\w.\)\]])[-\u2212])?"
    r"(?<![A-Za-z_]-)(?<![\w.])"
    rf"(?P<num>{_NUM_BODY})"
    r"(?!\d)"
)
_RANGE_TAIL = re.compile(rf"\s*(?:[{_DASHES}]|\bto\b)\s*")


def _norm_number(raw: str, negative: bool = False) -> str:
    cleaned = raw.replace(",", "")
    if cleaned.count(".") > 1:  # a version string, not a quantity
        return cleaned
    text = format(Decimal(cleaned).normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "-" + text if negative and text != "0" else text


def _iso(year: int, month: int, day: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _month_number(name: str) -> int:
    key = name.lower()
    return _MONTHS.get(key) or _MONTH_ABBR[key]


def _extract_dates_and_times(text: str) -> tuple[set[NumUnit], str]:
    """Dates and clock times found in text, and the text with all of them blanked out."""
    found: set[NumUnit] = set()
    chars = list(text)

    def take(match: re.Match[str], iso: str | None) -> None:
        if iso is not None:
            found.add((iso, "date"))
            start, end = match.span()
            chars[start:end] = " " * (end - start)

    for m in _ISO_DATE.finditer(text):
        take(m, _iso(int(m.group(1)), int(m.group(2)), int(m.group(3))))
    for m in _DMY_DATE.finditer(text):
        take(m, _iso(int(m.group(3)), _month_number(m.group(2)), int(m.group(1))))
    for m in _MDY_DATE.finditer(text):
        take(m, _iso(int(m.group(3)), _month_number(m.group(1)), int(m.group(2))))
    for m in _TIME.finditer(text):
        seconds = f":{m.group(3)}" if m.group(3) else ""
        found.add((f"{int(m.group(1)):02d}:{m.group(2)}{seconds}", "time"))
        start, end = m.span()
        chars[start:end] = " " * (end - start)
    return found, "".join(chars)


def _unit_at(text: str, pos: int) -> tuple[str, int]:
    """Normalised unit that starts at pos (just after a number), and where it ends."""
    m = _UNIT.match(text, pos)
    if m:
        if m.group("tdeg"):
            unit = m.group("tdeg").lower()[0]
        elif m.group("tbare"):
            unit = "c"
        elif m.group("pct"):
            unit = "%"
        else:
            word = m.group("word").lower()
            unit = _TIME_UNITS.get(word) or _OTHER_UNITS[word]
        per = _PER.match(text, m.end())
        if per:
            return f"{unit}_per_{_TIME_UNITS[per.group('base').lower()]}", per.end()
        return unit, m.end()
    per = _PER.match(text, pos) or _FILLER_PER.match(text, pos)
    if per:
        return f"per_{_TIME_UNITS[per.group('base').lower()]}", per.end()
    return "", pos


def extract_number_units(text: str) -> set[NumUnit]:
    """Normalised (number, unit) pairs and ISO dates found in text. Unit '' means bare."""
    found, rest = _extract_dates_and_times(_read_number_words(normalize("NFKC", text)))
    matches = list(_NUMBER.finditer(rest))
    range_starts: list[str] = []  # numbers that wait for the unit of the end of their range
    for i, m in enumerate(matches):
        number = _norm_number(m.group("num"), m.group("sign") is not None)
        unit, _ = _unit_at(rest, m.end())
        if (
            unit == ""
            and i + 1 < len(matches)
            and _RANGE_TAIL.fullmatch(rest, m.end(), matches[i + 1].start("num"))
        ):
            range_starts.append(number)
            continue
        found.update((earlier, unit) for earlier in range_starts)
        range_starts.clear()
        found.add((number, unit))
    return found


_UNIT_CANON = {**_TIME_UNITS, **_OTHER_UNITS}
_UNIT_WORDS = re.compile(
    rf"(?<!\w)(?:{_alternation([w for w in _UNIT_CANON if len(w) > 1])})(?!\w)", re.IGNORECASE
)


def normalise_quantities(text: str) -> str:
    """The text with dates and clock times blanked out, number words before a unit written as
    digits, and every unit word replaced by its normalised form ('minutes' -> 'min'). The answer
    checker compares the words of a sentence with the words of its sources on this text, so a
    quantity is judged by extract_number_units and not a second time as vocabulary."""
    _, rest = _extract_dates_and_times(_read_number_words(normalize("NFKC", text)))
    return _UNIT_WORDS.sub(lambda m: _UNIT_CANON[m.group(0).lower()], rest)
