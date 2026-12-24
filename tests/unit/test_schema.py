"""Final-answer schema and parser (plan 3.6)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from citebase.answer.schema import answer_json_schema, parse_answer

QUOTE = "Staff must restart the compressor within 10 min"


def answer(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "sentences": [
            {
                "text": "Restart within 10 min.",
                "citations": [{"passage_id": "p_00000001", "quote": QUOTE}],
            }
        ],
        "not_in_documents": False,
        "notes": "",
    }
    data.update(overrides)
    return data


def parse(data: Any) -> Any:
    return parse_answer(json.dumps(data))


def message_for(text: str) -> str:
    with pytest.raises(ValueError) as caught:
        parse_answer(text)
    assert type(caught.value) is ValueError  # a plain message, not a pydantic report
    assert "validation error" not in str(caught.value)
    return str(caught.value)


def test_schema_is_closed_and_has_no_length_keywords() -> None:
    schema = answer_json_schema()
    text = json.dumps(schema)
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["sentences", "not_in_documents", "notes"]
    for keyword in ("minLength", "maxLength", "minItems", "maxItems", "minimum", "maximum"):
        assert keyword not in text
    sentence = schema["properties"]["sentences"]["items"]
    assert sentence["additionalProperties"] is False
    assert sentence["properties"]["citations"]["items"]["required"] == ["passage_id", "quote"]


def test_valid_answer_parses() -> None:
    doc = parse(answer(notes="one source"))
    assert doc.sentences[0].citations[0].passage_id == "p_00000001"
    assert doc.notes == "one source"
    assert doc.not_in_documents is False


@pytest.mark.parametrize("fence", ["```json\n{}\n```", "```\n{}\n```", "  ```JSON\n{}```  \n"])
def test_fenced_json_is_accepted(fence: str) -> None:
    doc = parse_answer(fence.replace("{}", json.dumps(answer())))
    assert len(doc.sentences) == 1


def test_not_in_documents_alone_is_valid() -> None:
    doc = parse(answer(sentences=[], not_in_documents=True))
    assert doc.not_in_documents and doc.sentences == []


def test_missing_optional_keys_get_defaults() -> None:
    doc = parse({"sentences": answer()["sentences"]})
    assert doc.notes == "" and doc.not_in_documents is False


@pytest.mark.parametrize("text", ["", "not json", "{'a': 1}", '{"sentences": ['])
def test_invalid_json_is_a_plain_error(text: str) -> None:
    assert "not valid JSON" in message_for(text)


def test_a_non_object_is_rejected() -> None:
    assert "JSON object" in message_for("[1, 2]")


def test_eight_sentences_pass_and_nine_fail() -> None:
    sentence = answer()["sentences"][0]
    assert len(parse(answer(sentences=[sentence] * 8)).sentences) == 8
    assert "at most 8 sentences" in message_for(json.dumps(answer(sentences=[sentence] * 9)))


def test_citation_count_limits() -> None:
    citation = answer()["sentences"][0]["citations"][0]
    three = [{"text": "x y.", "citations": [citation] * 3}]
    assert parse(answer(sentences=three))
    four = [{"text": "x y.", "citations": [citation] * 4}]
    assert "1 to 3 citations, got 4" in message_for(json.dumps(answer(sentences=four)))
    none = [{"text": "x y.", "citations": []}]
    assert "1 to 3 citations, got 0" in message_for(json.dumps(answer(sentences=none)))


def with_quote(quote: str) -> str:
    sentence = {"text": "T.", "citations": [{"passage_id": "p_00000001", "quote": quote}]}
    return json.dumps(answer(sentences=[sentence]))


def test_quote_word_limits() -> None:
    five = "The unit restarts after alarm"  # 5 words, exactly 25 letters
    assert parse_answer(with_quote(five))
    assert "5 to 60 words, this one has 4" in message_for(
        with_quote("The unit restarts afterwards")
    )
    sixty = " ".join(["restart"[:3]] * 60)  # 60 words, 179 characters
    assert parse_answer(with_quote(sixty))
    assert "this one has 61" in message_for(with_quote(sixty + " now"))


def test_quote_needs_25_reduced_characters() -> None:
    assert "at least 25 letters and digits, this one has 5" in message_for(with_quote("a b c d e"))
    # punctuation and hyphens do not count towards the 25
    assert "at least 25" in message_for(with_quote("a-- b-- c-- d-- e-- f-- g-- h-- i--"))


def test_quote_character_cap() -> None:
    long_words = " ".join(["x" * 9] * 41)  # 41 words, 409 characters
    assert "at most 400 characters" in message_for(with_quote(long_words))


def test_the_boundary_quote_is_too_short_to_be_accepted() -> None:
    assert "words" in message_for(with_quote("1 0 min"))


@pytest.mark.parametrize(
    ("data", "fragment"),
    [
        (answer(extra=1), "unknown key in the answer: extra"),
        (answer(not_in_documents="no"), "true or false"),
        (answer(notes=3), "notes must be a string"),
        (answer(sentences="x"), "sentences must be a list"),
        (answer(sentences=[], not_in_documents=False), "at least one sentence"),
        (answer(not_in_documents=True), "sentences were given"),
        (answer(sentences=["text"]), "sentence 1 must be an object"),
        (answer(sentences=[{"text": " ", "citations": []}]), "text is empty"),
        (answer(sentences=[{"text": "x", "citations": "p"}]), "citations must be a list"),
        (answer(sentences=[{"text": "x", "citations": ["p"]}]), "citation 1 must be an object"),
        (
            answer(sentences=[{"text": "x", "citations": [{"passage_id": 4, "quote": QUOTE}]}]),
            "passage_id must be a string",
        ),
        (
            answer(
                sentences=[
                    {"text": "x", "citations": [{"passage_id": "p", "quote": QUOTE, "z": 1}]}
                ]
            ),
            "unknown key z",
        ),
    ],
)
def test_structure_errors_are_plain(data: dict[str, Any], fragment: str) -> None:
    assert fragment in message_for(json.dumps(data))
