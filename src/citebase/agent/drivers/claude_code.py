"""claude-code driver: one headless `claude -p` call per model step (RULES).

The command is the one verified in RULES, with the prompt on stdin instead of as an argument:

  claude -p --model <m> --effort low --tools "" --setting-sources "" --strict-mcp-config
         --disable-slash-commands --no-session-persistence --system-prompt <system + tools>
         --json-schema <step schema> --max-budget-usd 0.3 --output-format json

It is spawned without a shell (argv list, executable found with shutil.which), with CLAUDECODE
removed from the child's environment, in an empty temporary directory. The model answers with the
step schema {note, tool_calls:[{name (enum), input_json (string)}], final}; the result is read
from `.structured_output`. Only that, the usage counts and `total_cost_usd` are taken from the
JSON the CLI prints; error messages never quote stdout or stderr (they can hold paths and ids).

Tool call input is parsed strictly. Text that is not a JSON object becomes a tool call whose input
is {"_invalid_json": <text>}, which the loop's schema validation rejects like any bad input.
Tool call ids are deterministic: cc<step>_<position>.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from typing import Any

from citebase.agent.drivers.base import DriverError
from citebase.config import DEFAULT_MODEL
from citebase.models.agent import (
    AssistantTurn,
    DriverRequest,
    DriverStep,
    ToolCall,
    Usage,
    UserTurn,
)

# Windows allows about 32k characters for a whole command line; stay clear of it.
MAX_COMMAND_CHARS = 30000
INVALID_JSON_KEY = "_invalid_json"


def step_schema(tool_names: Sequence[str]) -> dict[str, Any]:
    """The structured-output schema of one step."""
    name: dict[str, Any] = {"type": "string"}
    if tool_names:
        name["enum"] = list(tool_names)
    return {
        "type": "object",
        "properties": {
            "note": {"type": "string"},
            "tool_calls": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"name": name, "input_json": {"type": "string"}},
                    "required": ["name", "input_json"],
                    "additionalProperties": False,
                },
            },
            "final": {"type": "string"},
        },
        "required": ["note", "tool_calls", "final"],
        "additionalProperties": False,
    }


def _compact(value: object) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, sort_keys=True)


def render_system(request: DriverRequest) -> str:
    parts = [request.system.rstrip(), "", "## Tools", ""]
    parts.append(
        "You cannot run tools yourself. To use one, put it in `tool_calls`: `name` is the tool "
        "name and `input_json` is a JSON object, written as a string, that matches the tool's "
        "input_schema. You may request several calls in one step."
    )
    for tool in request.tools:
        parts += [
            "",
            f"### {tool.name}",
            tool.description,
            f"input_schema: {_compact(tool.input_schema)}",
        ]
    parts += [
        "",
        "## How to reply",
        "",
        "Reply with the structured object only: `note` (one or two sentences saying what you "
        "decided and why, no private reasoning), `tool_calls` and `final`.",
        "- To call tools: `tool_calls` not empty and `final` an empty string.",
    ]
    if request.output_schema is not None:
        parts.append(
            "- To answer: `tool_calls` empty and `final` the answer as a JSON document written "
            f"as a string that matches this JSON Schema: {_compact(request.output_schema)}"
        )
    else:
        parts.append("- To answer: `tool_calls` empty and `final` the answer text.")
    return "\n".join(parts)


def _render_call(call: ToolCall) -> str:
    return f"  tool call {call.id}: {call.name} {_compact(call.input)}"


def render_transcript(request: DriverRequest) -> str:
    lines: list[str] = ["Transcript so far.", ""]
    for turn in request.turns:
        if isinstance(turn, UserTurn):
            if turn.text:
                lines += ["[user]", turn.text, ""]
            if turn.tool_results:
                lines.append("[tool results]")
                for r in turn.tool_results:
                    flag = " (error)" if r.is_error else ""
                    lines += [f"  result for {r.tool_call_id}{flag}:", r.content]
                lines.append("")
        elif isinstance(turn, AssistantTurn):
            step = turn.step
            lines.append("[assistant]")
            if step.note:
                lines.append(f"  note: {step.note}")
            lines += [_render_call(c) for c in step.tool_calls]
            if step.final is not None:
                lines += ["  final answer:", step.final]
            lines.append("")
    lines.append(f"This is model step {request.step_index}. Decide the next step.")
    return "\n".join(lines)


def parse_input_json(text: str) -> dict[str, Any]:
    """Strict: a JSON object or the marker dict. No fence stripping, no repair."""

    def reject(constant: str) -> Any:
        raise ValueError(constant)

    try:
        value = json.loads(text, parse_constant=reject)
    except ValueError:
        return {INVALID_JSON_KEY: text}
    if not isinstance(value, dict):
        return {INVALID_JSON_KEY: text}
    return value


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


class ClaudeCodeDriver:
    name = "claude-code"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        effort: str = "low",
        max_budget_usd: float = 0.3,
        timeout: float = 180.0,
        executable: Sequence[str] | None = None,
    ) -> None:
        """`executable` is the argv prefix that starts Claude Code; the default is the `claude`
        found on PATH when a step runs. Tests pass [python, fake_script]."""
        self.model = model
        self._effort = effort
        self._budget = max_budget_usd
        self._timeout = timeout
        self._executable = list(executable) if executable is not None else None

    # ------------------------------------------------------------------ command
    def _prefix(self) -> list[str]:
        if self._executable is not None:
            return list(self._executable)
        found = shutil.which("claude")
        if found is None:
            raise DriverError("the claude executable was not found on PATH")
        return [found]

    def build_command(self, system: str, schema: dict[str, Any]) -> list[str]:
        cmd = self._prefix() + [
            "-p",
            "--model",
            self.model,
            "--effort",
            self._effort,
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
            _compact(schema),
            "--max-budget-usd",
            f"{self._budget:g}",
            "--output-format",
            "json",
        ]
        if sum(len(a) + 3 for a in cmd) > MAX_COMMAND_CHARS:
            raise DriverError("system prompt and tool specs are too long for one command line")
        return cmd

    # ------------------------------------------------------------------ one call
    def _call(self, cmd: list[str], prompt: str) -> dict[str, Any]:
        env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as workdir:
            try:
                proc = subprocess.run(
                    cmd,
                    input=prompt.encode("utf-8"),  # bytes: no newline translation on Windows
                    capture_output=True,
                    cwd=workdir,
                    env=env,
                    timeout=self._timeout,
                    shell=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise DriverError(f"claude did not answer within {self._timeout:g} s") from exc
            except OSError as exc:
                raise DriverError(f"could not start claude: {type(exc).__name__}") from exc
        try:
            data = json.loads(proc.stdout.decode("utf-8", errors="replace"))
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise DriverError(
                f"claude exited with code {proc.returncode} and printed no JSON result"
            )
        if proc.returncode != 0 or data.get("is_error") is True:
            subtype = data.get("subtype")
            raise DriverError(
                f"claude failed (exit code {proc.returncode}, subtype {str(subtype)[:60]!r})"
            )
        return data

    # ------------------------------------------------------------------ step
    def next_step(self, request: DriverRequest) -> DriverStep:
        schema = step_schema([t.name for t in request.tools])
        cmd = self.build_command(render_system(request), schema)
        prompt = render_transcript(request)
        usage = Usage()
        for _attempt in (1, 2):
            data = self._call(cmd, prompt)
            usage = _add_usage(usage, _usage_from(data))
            step = _step_from(data, request.step_index, usage)
            if step is not None:
                return step
            # empty structured output: one retry, then give up
        raise DriverError("claude returned an empty structured output twice")


def _usage_from(data: dict[str, Any]) -> Usage:
    u = data.get("usage")
    u = u if isinstance(u, dict) else {}
    cost = data.get("total_cost_usd")
    return Usage(
        input_tokens=_int(u.get("input_tokens")),
        output_tokens=_int(u.get("output_tokens")),
        cache_read_tokens=_int(u.get("cache_read_input_tokens")),
        cache_write_tokens=_int(u.get("cache_creation_input_tokens")),
        cost_usd=float(cost)
        if isinstance(cost, (int, float)) and not isinstance(cost, bool)
        else 0.0,
    )


def _add_usage(a: Usage, b: Usage) -> Usage:
    return Usage(
        input_tokens=a.input_tokens + b.input_tokens,
        output_tokens=a.output_tokens + b.output_tokens,
        cache_read_tokens=a.cache_read_tokens + b.cache_read_tokens,
        cache_write_tokens=a.cache_write_tokens + b.cache_write_tokens,
        cost_usd=round(a.cost_usd + b.cost_usd, 6),
    )


def _step_from(data: dict[str, Any], step_index: int, usage: Usage) -> DriverStep | None:
    """A DriverStep, or None when the structured output is empty or unusable."""
    out = data.get("structured_output")
    if not isinstance(out, dict):
        return None
    raw_calls = out.get("tool_calls")
    calls_in = raw_calls if isinstance(raw_calls, list) else []
    final = out.get("final")
    final_text = final if isinstance(final, str) and final.strip() else None
    note = out.get("note")
    note_text = note.strip() if isinstance(note, str) else ""

    calls: list[ToolCall] = []
    for i, item in enumerate(calls_in):
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        text = item.get("input_json")
        calls.append(
            ToolCall(
                id=f"cc{step_index}_{i}",
                name=name if isinstance(name, str) else "",
                input=parse_input_json(text if isinstance(text, str) else ""),
            )
        )
    if not calls and final_text is None:
        return None
    # Tool calls win if the model gave both: the loop must see the evidence before any answer.
    if calls:
        return DriverStep(note=note_text, tool_calls=calls, usage=usage, stop_reason="tool_use")
    return DriverStep(note=note_text, final=final_text, usage=usage, stop_reason="end_turn")
