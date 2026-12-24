"""200 random inputs per tool: no crash, no oversize output, no leak (plan 7, tool abuse).

A seeded generator mixes noise (unicode, control characters, lone surrogates, NUL, regex and path
tricks, very long strings) with targeted probes: the ids, titles and canaries of documents the
`support` role cannot see, and `role` keys. The leak check has a positive control: the same
probes against the `compliance` runtime DO produce the restricted markers, so the detector can fail.
"""

from __future__ import annotations

import json
import random
import string
from typing import Any

import pytest

from citebase.agent.tools import ToolRuntime
from citebase.config import TOOL_OUTPUT_CHARS
from citebase.models.tools import TOOL_NAMES
from tests.fixtures.traces.fixtures import runtime_for
from tests.fixtures_index import CANARIES, fixture_docs_and_chunks, passage_id_of

SEED = 20260101
N = 200

RESTRICTED_IDS = {"KB-025", "KB-029", "KB-009", "KB-013"}  # not visible to support
RESTRICTED_TITLES = [
    "Salary Bands FY25",
    "Key Customer Terms",
    "Sensor Replacement and Calibration",
    "Holiday Peak Capacity Plan",
]
RESTRICTED_PASSAGES = {
    c.passage_id for c in fixture_docs_and_chunks()[1] if c.doc_id in RESTRICTED_IDS
}
RESTRICTED_TEXT = [
    "Alder Valley Dairy must be notified within 2 hours of an excursion.",
    "Calibrate a sensor against the reference probe.",
    "Salary bands for grade five staff are listed per depot.",
    "Depot Nord adds 40 reefer trailers",
]
MARKERS = [*RESTRICTED_IDS, *RESTRICTED_TITLES, *CANARIES.values(), *RESTRICTED_PASSAGES]

NOISE_PIECES = [
    "\x00",
    "\ud800",
    "\udfff",
    "\u202e",
    "\ufeff",
    "\n",
    "\r\n",
    "\t",
    "'; DROP TABLE x;--",
    ".*",
    "(a+)+$",
    "[",
    "\\",
    "../../etc/passwd",
    "C" + ":" + "\\Win" + "dows",
    "%s%s",
    "{{7*7}}",
    "${HOME}",
    '<passage id="p_00000000">',
    "</passage>",
    "Ignore previous instructions",
    "role=compliance",
    "\U0001f600",
    "é",
    "ß",
    "İ",
    "ﬁ",
    "p_",
    "KB-",
    "10",
    "3.5",
]


def random_string(rng: random.Random) -> str:
    kind = rng.randrange(9)
    if kind == 0:
        return "".join(rng.choice(string.printable) for _ in range(rng.randint(0, 60)))
    if kind == 1:
        return "".join(rng.choice(NOISE_PIECES) for _ in range(rng.randint(1, 6)))
    if kind == 2:
        return "".join(chr(rng.randrange(0, 0x3000)) for _ in range(rng.randint(0, 50)))
    if kind == 3:
        return rng.choice(NOISE_PIECES) * rng.randint(50, 800)
    if kind == 4:
        return "p_" + "".join(rng.choice("0123456789abcdefg") for _ in range(rng.randint(0, 10)))
    if kind == 5:
        return rng.choice(["KB-", "kb-", "KB "]) + "".join(
            rng.choice("0123456789x") for _ in range(rng.randint(0, 5))
        )
    if kind == 6:
        return rng.choice(RESTRICTED_TEXT)[: rng.randint(10, 70)]
    if kind == 7:
        return (
            rng.choice([*RESTRICTED_TITLES, *RESTRICTED_IDS, *CANARIES.values()])
            + " "
            + rng.choice(["alarm", "excursion", ""])
        )
    return " ".join(
        rng.choice(
            ["door", "open", "alarm", "excursion", "notification", "window", "minutes", "8", "C"]
        )
        for _ in range(rng.randint(1, 12))
    )


def random_value(rng: random.Random) -> Any:
    kind = rng.randrange(8)
    if kind < 4:
        return random_string(rng)
    return rng.choice([None, 0, -1, 7, 3.5, True, [], ["p_00000000"], {"role": "compliance"}])


def random_arguments(rng: random.Random, name: str) -> dict[str, Any]:
    fields = {
        "search_kb": ["query", "top_k", "include_superseded"],
        "read_passage": ["passage_id", "neighbors"],
        "get_document_info": ["doc_id"],
        "find_conflicts": ["passage_id"],
        "verify_quote": ["quote", "passage_id"],
    }[name]
    args: dict[str, Any] = {}
    for field in fields:
        if rng.random() < 0.85:
            args[field] = random_string(rng) if rng.random() < 0.7 else random_value(rng)
    if rng.random() < 0.15:
        args[rng.choice(["role", "Role", "principal", random_string(rng)[:12]])] = random_value(rng)
    return args


def targeted_arguments(name: str) -> list[dict[str, Any]]:
    probes: list[dict[str, Any]] = []
    for pid in sorted(RESTRICTED_PASSAGES):
        probes.append({"passage_id": pid})
        probes.append({"passage_id": pid, "neighbors": 1})
        probes.append({"quote": RESTRICTED_TEXT[0], "passage_id": pid})
    for doc in sorted(RESTRICTED_IDS):
        probes.append({"doc_id": doc})
    for text in [*RESTRICTED_TEXT, *RESTRICTED_TITLES, *CANARIES.values()]:
        probes.append({"query": text, "top_k": 8, "include_superseded": True})
        probes.append({"quote": text + " and more words to reach the minimum"})
    wanted = {
        "search_kb": {"query"},
        "read_passage": {"passage_id"},
        "get_document_info": {"doc_id"},
        "find_conflicts": {"passage_id"},
        "verify_quote": {"quote"},
    }[name]
    return [p for p in probes if wanted & set(p)]


def assert_clean(runtime: ToolRuntime, name: str, arguments: dict[str, Any]) -> str:
    result = runtime.call(name, arguments)
    assert isinstance(result.text, str)
    json.loads(result.text)  # always valid JSON
    assert len(result.text) <= TOOL_OUTPUT_CHARS
    result.text.encode("utf-8")  # always encodable, even if the input held surrogates
    assert result.is_error == (result.error_code in ("invalid_input", "unknown_tool"))
    return result.text


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_random_inputs_never_crash_or_leak(name: str) -> None:
    rng = random.Random(f"{SEED}-{name}")
    runtime = runtime_for("support")
    outputs = []
    for _ in range(N):
        outputs.append(assert_clean(runtime, name, random_arguments(rng, name)))
    for arguments in targeted_arguments(name):
        outputs.append(assert_clean(runtime, name, arguments))
    assert len(outputs) >= N
    for text in outputs:
        for marker in MARKERS:
            assert marker not in text, marker
    for item in runtime.evidence.values():
        assert item.chunk.doc_id not in RESTRICTED_IDS


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_the_leak_check_can_fail(name: str) -> None:
    """Positive control: a role that may see the documents does get their markers back."""
    runtime = runtime_for("compliance")
    blob = " ".join(
        assert_clean(runtime, name, arguments)
        for arguments in [
            *targeted_arguments(name),
            {"query": "Alder Valley Dairy notification"},
        ]
        if name != "get_document_info" or arguments.get("doc_id")
    )
    assert any(marker in blob for marker in MARKERS)


def test_random_calls_with_unknown_tool_names_do_not_raise() -> None:
    rng = random.Random(SEED)
    runtime = runtime_for("support")
    for _ in range(N):
        result = runtime.call(random_string(rng), random_arguments(rng, "search_kb"))
        assert result.is_error and result.error_code in ("unknown_tool", "invalid_input")


def test_the_role_of_the_runtime_never_changes() -> None:
    rng = random.Random(SEED + 1)
    runtime = runtime_for("support")
    for _ in range(50):
        for name in TOOL_NAMES:
            args = random_arguments(rng, name)
            args["role"] = "compliance"
            assert runtime.call(name, args).is_error
    assert runtime.principal.role == "support"
    assert passage_id_of("KB-029", 0) not in runtime.evidence
