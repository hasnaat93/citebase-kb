"""Number-with-unit and date extraction (plan 3.6 step 3, 3.5 conflict detection).

Owner: answer-safety worker. Used by the checker and by ingest.relations, so keep it pure and
dependency-free. Normalised pairs: digits compared as digits ('10' == '10.0'), units normalised
(min, minutes, minute -> 'min'; C, degC, deg C, degrees C -> 'c'; s, sec, seconds -> 's';
h, hours -> 'h'; km; %; 'per min', '/min' -> 'per_min'; ...). Dates become ('2025-09-30', 'date').
"""

from __future__ import annotations

NumUnit = tuple[str, str]  # (normalised number, normalised unit); unit '' when bare


def extract_number_units(text: str) -> set[NumUnit]:
    raise NotImplementedError
