"""Tokenizer and stemmer (plan 3.5)."""

from __future__ import annotations

import pytest

from citebase.retrieval.tokenize import STOPWORDS, content_words, stem, tokenize


def test_lowercase_nfkc_and_soft_hyphen() -> None:
    assert tokenize("\uff21\uff2c\uff21\uff32\uff2d") == ["alarm"]  # full-width capitals
    assert tokenize("ree\u00adfer") == tokenize("reefer") == ["reefer"]
    assert tokenize("\ufb01nal") == ["final"]  # ligature folded by NFKC


def test_numbers_and_codes_are_kept_whole() -> None:
    assert tokenize("10 minutes") == ["10", "minut"]
    assert tokenize("limit 3.5 C") == ["limit", "3.5", "c"]
    assert tokenize("p95 latency v2.1") == ["p95", "latency", "v2.1"]
    assert tokenize("2025-09-30") == ["2025", "09", "30"]
    # a full stop at the end of a sentence is not part of the number
    assert tokenize("after 10. Then call") == ["10", "call"]


def test_hyphen_apostrophe_and_possessive() -> None:
    assert tokenize("door-open") == ["door", "open"]
    assert tokenize("the customer's dairy") == ["customer", "dairy"]
    assert tokenize("don\u2019t") == ["dont"]


def test_stopwords_are_dropped_but_negation_and_modals_stay() -> None:
    assert tokenize("What is the alarm") == ["alarm"]
    assert tokenize("must not exceed") == ["must", "not", "exceed"]
    assert {"what", "how", "does", "the"} <= STOPWORDS
    assert not {"not", "no", "must", "may", "shall"} & STOPWORDS


@pytest.mark.parametrize(
    "forms",
    [
        ("alarm", "alarms"),
        ("notify", "notifies", "notified", "notifying"),
        ("make", "makes", "making"),
        ("trip", "tripped", "tripping", "trips"),
        ("run", "runs", "running"),
        ("policy", "policies"),
        ("excursion", "excursions"),
        ("store", "stored", "storing"),
        ("box", "boxes"),
        ("class", "classes"),
        ("door", "doors"),
        ("exceed", "exceeds", "exceeded", "exceeding"),
        ("use", "uses", "used", "using"),
        ("add", "adds", "added", "adding"),
        ("calibrate", "calibrates", "calibrated", "calibrating"),
        ("status", "statuses"),
    ],
)
def test_stemmer_maps_the_forms_of_a_word_together(forms: tuple[str, ...]) -> None:
    assert len({stem(f) for f in forms}) == 1, forms


def test_stemmer_leaves_other_words_and_digit_tokens_alone() -> None:
    for word in ("status", "address", "analysis", "reefer", "calibration", "p95", "v2.1", "10"):
        assert stem(word) == word
    assert stem("string") == "string"  # "str" has no vowel: not treated as -ing
    assert stem("alarm") != stem("alert")


def test_unknown_random_token_stays_one_token() -> None:
    assert tokenize("qk3fa9c1d2e0") == ["qk3fa9c1d2e0"]


def test_content_words_are_distinct_in_first_seen_order() -> None:
    assert content_words("door alarm, DOOR alarms and the door") == ["door", "alarm"]
    assert content_words("the and of") == []
    assert content_words("") == []


def test_tokenize_is_deterministic_and_keeps_repeats() -> None:
    text = "Alarm alarm ALARM"
    assert tokenize(text) == tokenize(text) == ["alarm"] * 3
