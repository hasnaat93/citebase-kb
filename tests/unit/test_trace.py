"""agent.trace: decisions hash, save and load, scrubbing of environment fields (plan 4, AC16, AC17)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from citebase.agent.scrub import find_leaks
from citebase.agent.trace import (
    canonical_json,
    compute_decisions_hash,
    digest12,
    load_trace,
    save_trace,
    with_hash,
)
from citebase.models.agent import Trace
from tests.fixtures.traces.fixtures import committed_trace_path

TRACE = load_trace(committed_trace_path("fx-answered"))


def edited(trace: Trace, **changes: object) -> Trace:
    return trace.model_copy(update=changes)


def test_canonical_json_is_sorted_and_compact() -> None:
    assert canonical_json({"b": 1, "a": [1, {"d": 2, "c": 3}]}) == '{"a":[1,{"c":3,"d":2}],"b":1}'
    assert canonical_json({"x": "é"}) == '{"x":"\\u00e9"}'
    assert canonical_json({"x": "é"}, ensure_ascii=False) == '{"x":"é"}'


def test_digest_is_twelve_hex_and_accepts_lone_surrogates() -> None:
    assert len(digest12("abc")) == 12 and digest12("abc") == "a9993e364706"
    assert len(digest12("a\ud800b")) == 12


def test_hash_is_stable_and_twelve_hex() -> None:
    assert compute_decisions_hash(TRACE) == compute_decisions_hash(TRACE.model_copy(deep=True))
    assert len(TRACE.decisions_hash) == 12 and TRACE.decisions_hash == compute_decisions_hash(TRACE)


def test_hash_covers_model_text_prompt_and_final() -> None:
    base = compute_decisions_hash(TRACE)
    steps = [s.model_copy(deep=True) for s in TRACE.steps]
    steps[0].decision.note += "."
    assert compute_decisions_hash(edited(TRACE, steps=steps)) != base
    steps = [s.model_copy(deep=True) for s in TRACE.steps]
    steps[0].decision.tool_calls[0].input["query"] += " x"
    assert compute_decisions_hash(edited(TRACE, steps=steps)) != base
    assert compute_decisions_hash(edited(TRACE, final_text=(TRACE.final_text or "") + " ")) != base
    header = TRACE.header.model_copy(update={"prompt_hash": "0" * 12})
    assert compute_decisions_hash(edited(TRACE, header=header)) != base


def test_hash_covers_the_role_and_the_question() -> None:
    base = compute_decisions_hash(TRACE)
    for update in ({"role": "compliance"}, {"question": TRACE.header.question + "?"}):
        header = TRACE.header.model_copy(update=update)
        assert compute_decisions_hash(edited(TRACE, header=header)) != base


def test_a_changed_recording_role_fails_to_load(tmp_path: Path) -> None:
    data = json.loads(committed_trace_path("fx-answered").read_text(encoding="utf-8"))
    data["header"]["role"] = "compliance"
    path = tmp_path / "t.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="trace was edited"):
        load_trace(path)


def test_hash_ignores_what_is_not_a_model_decision() -> None:
    base = compute_decisions_hash(TRACE)
    steps = [s.model_copy(deep=True) for s in TRACE.steps]
    steps[0].result_digests = ["000000000000"]
    header = TRACE.header.model_copy(update={"title": "another title", "commit": "abc"})
    assert compute_decisions_hash(edited(TRACE, steps=steps, header=header)) == base


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    save_trace(TRACE, path)
    assert load_trace(path) == TRACE
    raw = path.read_bytes()
    assert raw.endswith(b"\n") and b"\r" not in raw
    data = json.loads(raw)
    assert list(data) == sorted(data)  # sorted keys, canonical file


def test_edited_model_text_fails_to_load(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    save_trace(TRACE, path)
    text = path.read_text(encoding="utf-8")
    note = TRACE.steps[0].decision.note
    assert note in text
    path.write_text(text.replace(note, note.replace("alarm", "ALARM")), encoding="utf-8")
    with pytest.raises(ValueError, match="trace was edited"):
        load_trace(path)


@pytest.mark.parametrize("what", ["final", "tool_input", "hash_removed", "hash_wrong"])
def test_other_edits_also_fail(tmp_path: Path, what: str) -> None:
    data = json.loads(committed_trace_path("fx-answered").read_text(encoding="utf-8"))
    if what == "final":
        data["final_text"] = data["final_text"].replace("10 minutes", "12 minutes")
    elif what == "tool_input":
        data["steps"][0]["decision"]["tool_calls"][0]["input"]["query"] = "something else"
    elif what == "hash_removed":
        data["decisions_hash"] = ""
    else:
        data["decisions_hash"] = "0" * 12
    path = tmp_path / "t.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="trace was edited"):
        load_trace(path)


def test_save_scrubs_header_environment_fields_only(tmp_path: Path) -> None:
    home = str(Path.home())
    header = TRACE.header.model_copy(
        update={"attempts_note": f"recorded in {home}", "commit": f"{home}/repo"}
    )
    dirty = with_hash(edited(TRACE, header=header))
    path = tmp_path / "t.json"
    save_trace(dirty, path)
    assert find_leaks(path.read_text(encoding="utf-8")) == []
    loaded = load_trace(path)
    assert "<home>" in loaded.header.attempts_note
    assert loaded.steps == TRACE.steps and loaded.final_text == TRACE.final_text


def test_save_refuses_model_text_with_environment_strings(tmp_path: Path) -> None:
    home = str(Path.home())
    steps = [s.model_copy(deep=True) for s in TRACE.steps]
    steps[0].decision.note = f"I looked in {home} first"
    path = tmp_path / "t.json"
    with pytest.raises(ValueError, match="not saved"):
        save_trace(edited(TRACE, steps=steps), path)
    assert not path.exists()


def test_committed_fixture_traces_are_clean() -> None:
    folder = committed_trace_path("x").parent
    for path in sorted(folder.glob("*.json")):
        assert find_leaks(path.read_text(encoding="utf-8")) == [], path.name
        load_trace(path)


def test_ordinary_text_that_only_looks_like_a_path_after_json_escaping_is_saved(
    tmp_path: Path,
) -> None:
    # A letter, a colon and a line break become letter, colon, backslash, n once JSON-encoded,
    # which looks like a drive path. Each string is checked as it is, so this saves.
    note = "Options were " + "A" + ":" + "\n" + "first, B" + ":" + "\n" + "second"
    steps = [s.model_copy(deep=True) for s in TRACE.steps]
    steps[0].decision.note = note
    path = tmp_path / "t.json"
    save_trace(edited(TRACE, steps=steps), path)
    assert load_trace(path).steps[0].decision.note == note


def test_a_real_path_inside_a_nested_model_string_is_still_refused(tmp_path: Path) -> None:
    home = str(Path.home())
    steps = [s.model_copy(deep=True) for s in TRACE.steps]
    steps[0].decision.tool_calls[0].input["query"] = f"look at {home}"
    with pytest.raises(ValueError, match="not saved"):
        save_trace(edited(TRACE, steps=steps), tmp_path / "t.json")
