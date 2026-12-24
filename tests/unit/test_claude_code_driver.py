"""ClaudeCodeDriver against a fake `claude` (a Python script), no model and no network.

Most tests start the fake through the driver's `executable` argument ([python, fake.py]) because a
plain script cannot be found by shutil.which on Windows. One test puts a launcher named `claude`
on PATH to cover the default lookup.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest

from citebase.agent.drivers.base import DriverError
from citebase.agent.drivers.claude_code import (
    INVALID_JSON_KEY,
    MAX_COMMAND_CHARS,
    ClaudeCodeDriver,
    render_system,
    render_transcript,
    step_schema,
)
from citebase.config import DEFAULT_MODEL
from citebase.models.agent import (
    AssistantTurn,
    DriverRequest,
    DriverStep,
    ToolCall,
    ToolDescriptor,
    ToolResultMsg,
    UserTurn,
)

FAKE = r"""
import json, os, sys, time
log_path = os.environ["FAKE_LOG"]
script = json.load(open(os.environ["FAKE_SCRIPT"], encoding="utf-8"))
stdin = sys.stdin.buffer.read().decode("utf-8")
try:
    n = sum(1 for _ in open(log_path, encoding="utf-8"))
except FileNotFoundError:
    n = 0
with open(log_path, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({
        "argv": sys.argv[1:],
        "stdin": stdin,
        "cwd": os.getcwd(),
        "cwd_entries": os.listdir("."),
        "has_claudecode": "CLAUDECODE" in os.environ,
    }) + "\n")
reply = script[min(n, len(script) - 1)]
if reply.get("sleep"):
    time.sleep(reply["sleep"])
sys.stdout.buffer.write(reply["stdout"].encode("utf-8"))
sys.exit(reply.get("exit", 0))
"""

TOOLS = [
    ToolDescriptor(
        name="search_kb",
        description="Search the knowledge base.",
        input_schema={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
    ),
    ToolDescriptor(
        name="read_passage",
        description="Read one passage.",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    ),
]
OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {"notes": {"type": "string"}},
    "required": ["notes"],
    "additionalProperties": False,
}


def result(
    structured: Any,
    *,
    is_error: bool = False,
    subtype: str = "success",
    cost: float = 0.0123,
    usage: dict[str, int] | None = None,
) -> str:
    """Shaped like the JSON the CLI prints, including fields the driver must not carry over."""
    return json.dumps(
        {
            "type": "result",
            "subtype": subtype,
            "is_error": is_error,
            "total_cost_usd": cost,
            "usage": usage
            or {
                "input_tokens": 3,
                "cache_creation_input_tokens": 400,
                "cache_read_input_tokens": 50,
                "output_tokens": 70,
            },
            "session_id": SESSION_ID,
            "uuid": RESULT_UUID,
            "result": "text",
            "structured_output": structured,
        }
    )


SESSION_ID = str(uuid.uuid4())
RESULT_UUID = str(uuid.uuid4())


class Harness:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.dir = tmp_path
        self.script_path = tmp_path / "fake_claude.py"
        self.script_path.write_text(FAKE, encoding="utf-8")
        self.log = tmp_path / "calls.jsonl"
        self.replies = tmp_path / "replies.json"
        monkeypatch.setenv("FAKE_LOG", str(self.log))
        monkeypatch.setenv("FAKE_SCRIPT", str(self.replies))
        monkeypatch.setenv("CLAUDECODE", "1")

    def script(self, *replies: dict[str, Any]) -> None:
        self.replies.write_text(json.dumps(list(replies)), encoding="utf-8")

    def driver(self, **kw: Any) -> ClaudeCodeDriver:
        return ClaudeCodeDriver(executable=[sys.executable, str(self.script_path)], **kw)

    def calls(self) -> list[dict[str, Any]]:
        if not self.log.exists():
            return []
        return [json.loads(x) for x in self.log.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Harness:
    return Harness(tmp_path, monkeypatch)


def req(turns: list[Any] | None = None, step_index: int = 0, **kw: Any) -> DriverRequest:
    return DriverRequest(
        system="You answer from tool results only.",
        tools=TOOLS,
        turns=turns or [UserTurn(text="What is the door-open alarm delay? Ünïcode ok")],
        step_index=step_index,
        **kw,
    )


def ok(structured: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return {"stdout": result(structured, **kw)}


def tool_step(*calls: tuple[str, str], note: str = "search first") -> dict[str, Any]:
    return {
        "note": note,
        "tool_calls": [{"name": n, "input_json": j} for n, j in calls],
        "final": "",
    }


def test_command_line_is_the_verified_one(fake: Harness) -> None:
    fake.script(ok(tool_step(("search_kb", '{"query": "door"}'))))
    request = req(output_schema=OUTPUT_SCHEMA)
    fake.driver().next_step(request)
    (call,) = fake.calls()
    argv = call["argv"]
    system = render_system(request)
    schema = json.dumps(
        step_schema(["search_kb", "read_passage"]),
        separators=(",", ":"),
        ensure_ascii=False,
        sort_keys=True,
    )
    assert argv == [
        "-p",
        "--model",
        DEFAULT_MODEL,
        "--effort",
        "low",
        "--tools",
        "",
        "--setting-sources",
        "",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--system-prompt",
        system,
        "--json-schema",
        schema,
        "--max-budget-usd",
        "0.3",
        "--output-format",
        "json",
    ]
    # tool enum is in the schema
    parsed = json.loads(argv[argv.index("--json-schema") + 1])
    assert parsed["properties"]["tool_calls"]["items"]["properties"]["name"]["enum"] == [
        "search_kb",
        "read_passage",
    ]
    assert set(parsed["required"]) == {"note", "tool_calls", "final"}


def test_model_effort_and_budget_are_overridable(fake: Harness) -> None:
    fake.script(ok(tool_step(("search_kb", "{}"))))
    fake.driver(model="claude-sonnet-5-6", effort="medium", max_budget_usd=0.05).next_step(req())
    argv = fake.calls()[0]["argv"]
    assert argv[argv.index("--model") + 1] == "claude-sonnet-5-6"
    assert argv[argv.index("--effort") + 1] == "medium"
    assert argv[argv.index("--max-budget-usd") + 1] == "0.05"


def test_env_cwd_and_stdin(fake: Harness) -> None:
    fake.script(ok(tool_step(("search_kb", '{"query": "x"}'))))
    request = req(
        [
            UserTurn(text="What is the door-open alarm delay? Ünïcode ok"),
            AssistantTurn(
                step=DriverStep(
                    note="searching",
                    tool_calls=[ToolCall(id="cc0_0", name="search_kb", input={"query": "door"})],
                )
            ),
            UserTurn(
                tool_results=[
                    ToolResultMsg(tool_call_id="cc0_0", content='{"hits": []}'),
                    ToolResultMsg(tool_call_id="cc0_1", content="bad input", is_error=True),
                ]
            ),
        ],
        step_index=1,
    )
    fake.driver().next_step(request)
    (call,) = fake.calls()
    assert call["has_claudecode"] is False  # removed from the child's environment
    assert os.environ["CLAUDECODE"] == "1"  # but not from ours
    assert call["cwd_entries"] == []  # empty temp dir
    assert Path(call["cwd"]).resolve() != Path.cwd().resolve()
    assert not Path(call["cwd"]).exists()  # and removed afterwards
    stdin = call["stdin"]
    assert "Ünïcode ok" in stdin
    assert "tool call cc0_0: search_kb" in stdin
    assert 'result for cc0_0:\n{"hits": []}' in stdin
    assert "result for cc0_1 (error):" in stdin
    assert "Decide the next step." in stdin
    assert "\r" not in stdin  # bytes on stdin: no newline translation on Windows
    assert "Ünïcode" not in " ".join(call["argv"])  # the transcript is not on the command line


def test_parses_parallel_tool_calls_usage_and_cost(fake: Harness) -> None:
    fake.script(
        ok(
            tool_step(
                ("search_kb", '{"query": "door open"}'),
                ("read_passage", "{}"),
                note="two calls",
            )
        )
    )
    step = fake.driver().next_step(req(step_index=3))
    assert step.stop_reason == "tool_use"
    assert step.final is None
    assert step.note == "two calls"
    assert [(c.id, c.name, c.input) for c in step.tool_calls] == [
        ("cc3_0", "search_kb", {"query": "door open"}),
        ("cc3_1", "read_passage", {}),
    ]
    assert step.usage.input_tokens == 3
    assert step.usage.output_tokens == 70
    assert step.usage.cache_read_tokens == 50
    assert step.usage.cache_write_tokens == 400
    assert step.usage.cost_usd == pytest.approx(0.0123)
    assert step.raw_content is None
    dumped = step.model_dump_json()
    assert SESSION_ID not in dumped and RESULT_UUID not in dumped  # ids are not carried over


def test_final_answer_step(fake: Harness) -> None:
    fake.script(ok({"note": "enough evidence", "tool_calls": [], "final": '{"notes": "x"}'}))
    step = fake.driver().next_step(req(output_schema=OUTPUT_SCHEMA))
    assert step.final == '{"notes": "x"}'
    assert step.tool_calls == []
    assert step.stop_reason == "end_turn"
    assert fake.calls()[0]["stdin"]  # one call only


def test_tool_calls_win_when_the_model_also_sends_a_final(fake: Harness) -> None:
    structured = tool_step(("search_kb", '{"query": "q"}'))
    structured["final"] = '{"notes": "premature"}'
    fake.script(ok(structured))
    step = fake.driver().next_step(req())
    assert step.final is None and len(step.tool_calls) == 1


@pytest.mark.parametrize(
    "bad",
    [
        '{"query": "unterminated',
        "not json at all",
        "[1, 2]",
        '"just a string"',
        "",
        '{"query": NaN}',
        "```json\n{}\n```",
    ],
)
def test_invalid_input_json_becomes_a_rejectable_call_not_a_crash(fake: Harness, bad: str) -> None:
    fake.script(ok(tool_step(("search_kb", bad))))
    step = fake.driver().next_step(req())
    (call,) = step.tool_calls
    assert call.name == "search_kb"
    assert call.input == {
        INVALID_JSON_KEY: bad
    }  # schema validation (additionalProperties) rejects it


def test_unknown_tool_name_is_passed_through_for_the_policy_to_reject(fake: Harness) -> None:
    fake.script(ok(tool_step(("delete_everything", "{}"))))
    (call,) = fake.driver().next_step(req()).tool_calls
    assert call.name == "delete_everything"


def test_empty_structured_output_is_retried_once_and_usage_is_summed(fake: Harness) -> None:
    fake.script(
        ok({"note": "hm", "tool_calls": [], "final": ""}, cost=0.01),
        ok(tool_step(("search_kb", '{"query": "x"}')), cost=0.02),
    )
    step = fake.driver().next_step(req())
    assert len(fake.calls()) == 2
    assert fake.calls()[0]["stdin"] == fake.calls()[1]["stdin"]
    assert step.tool_calls[0].name == "search_kb"
    assert step.usage.cost_usd == pytest.approx(0.03)
    assert step.usage.output_tokens == 140


@pytest.mark.parametrize("structured", [None, "text", {"note": "n"}, {"tool_calls": []}])
def test_missing_or_empty_structured_output_twice_is_a_driver_error(
    fake: Harness, structured: Any
) -> None:
    fake.script(ok(structured))
    with pytest.raises(DriverError, match="empty structured output"):
        fake.driver().next_step(req())
    assert len(fake.calls()) == 2  # exactly one retry


def test_cli_error_result_is_a_driver_error_without_stdout_content(fake: Harness) -> None:
    fake.script(
        {
            "stdout": result(None, is_error=True, subtype="error_max_budget_usd"),
            "exit": 1,
        }
    )
    with pytest.raises(DriverError) as err:
        fake.driver().next_step(req())
    text = str(err.value)
    assert "error_max_budget_usd" in text
    assert SESSION_ID not in text and RESULT_UUID not in text
    assert len(fake.calls()) == 1  # not retried


def test_non_json_output_is_a_driver_error(fake: Harness) -> None:
    fake.script({"stdout": "Segmentation noise from the private location", "exit": 3})
    with pytest.raises(DriverError) as err:
        fake.driver().next_step(req())
    assert "private" not in str(err.value)
    assert "3" in str(err.value)


def test_timeout_is_a_driver_error(fake: Harness) -> None:
    fake.script({"stdout": result(tool_step(("search_kb", "{}"))), "sleep": 20})
    with pytest.raises(DriverError, match="did not answer within"):
        fake.driver(timeout=1.0).next_step(req())


def test_missing_claude_is_a_driver_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(DriverError, match="not found on PATH"):
        ClaudeCodeDriver().next_step(req())


def test_unstartable_executable_is_a_driver_error(tmp_path: Path) -> None:
    missing = str(tmp_path / "no_such_program")
    with pytest.raises(DriverError, match="could not start claude"):
        ClaudeCodeDriver(executable=[missing]).next_step(req())


def test_command_line_over_the_limit_is_refused_before_spawning(fake: Harness) -> None:
    fake.script(ok(tool_step(("search_kb", "{}"))))
    big = DriverRequest(
        system="x" * MAX_COMMAND_CHARS,
        tools=TOOLS,
        turns=[UserTurn(text="Q")],
        step_index=0,
    )
    with pytest.raises(DriverError, match="too long"):
        fake.driver().next_step(big)
    assert fake.calls() == []


def test_long_transcripts_go_through_stdin_not_the_command_line(fake: Harness) -> None:
    fake.script(ok(tool_step(("search_kb", "{}"))))
    long_result = "passage text " * 6000  # about 78k characters
    request = req(
        [
            UserTurn(text="Q"),
            AssistantTurn(
                step=DriverStep(tool_calls=[ToolCall(id="cc0_0", name="search_kb", input={})])
            ),
            UserTurn(tool_results=[ToolResultMsg(tool_call_id="cc0_0", content=long_result)]),
        ],
        step_index=1,
    )
    fake.driver().next_step(request)
    (call,) = fake.calls()
    assert long_result in call["stdin"]
    assert sum(len(a) for a in call["argv"]) < MAX_COMMAND_CHARS


def test_default_lookup_finds_claude_on_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """shutil.which resolves a launcher named `claude`; the fake ignores its arguments."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    reply = tmp_path / "reply.txt"
    reply.write_text(result(tool_step(("search_kb", '{"query": "p"}'))), encoding="utf-8")
    script = tmp_path / "cat_reply.py"
    script.write_text(
        "import sys\nsys.stdin.read()\n"
        f"sys.stdout.write(open({str(reply)!r}, encoding='utf-8').read())\n",
        encoding="utf-8",
    )
    if os.name == "nt":
        launcher = bin_dir / "claude.cmd"
        launcher.write_text(f'@echo off\r\n"{sys.executable}" "{script}"\r\n', encoding="utf-8")
    else:
        launcher = bin_dir / "claude"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}"\n', encoding="utf-8")
        launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))
    # a minimal system text keeps the command line free of characters cmd.exe treats specially
    request = DriverRequest(
        system="Pick the next step.",
        tools=[TOOLS[0]],
        turns=[UserTurn(text="Q")],
        step_index=0,
    )
    step = ClaudeCodeDriver().next_step(request)
    assert step.tool_calls[0].name == "search_kb"
    assert step.tool_calls[0].input == {"query": "p"}


def test_render_system_lists_tools_and_the_answer_schema() -> None:
    text = render_system(req(output_schema=OUTPUT_SCHEMA))
    assert text.startswith("You answer from tool results only.")
    assert "### search_kb" in text and "### read_passage" in text
    assert '"required":["query"]' in text
    assert '"required":["notes"]' in text  # output schema, for `final`
    assert "input_json" in text


def test_render_transcript_shows_assistant_final_and_repair_turn() -> None:
    request = req(
        [
            UserTurn(text="Q"),
            AssistantTurn(step=DriverStep(note="done", final='{"notes": "bad"}')),
            UserTurn(text="Your final answer was not valid. Fix it."),
        ],
        step_index=2,
    )
    text = render_transcript(request)
    assert "final answer:" in text and '{"notes": "bad"}' in text
    assert text.rstrip().endswith("This is model step 2. Decide the next step.")
