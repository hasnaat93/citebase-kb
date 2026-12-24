"""AC14: the Anthropic driver against the real wire shape, through a local fake HTTP server.

The server is stdlib http.server in a thread on a random port, reached through base_url. It
records every request body and answers with scripted Messages replies. This proves the request
and reply handling only. It is NOT a run against the live API.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from citebase.agent.drivers.anthropic_driver import AnthropicDriver
from citebase.agent.drivers.base import DriverError
from citebase.config import DEFAULT_MODEL
from citebase.models.agent import (
    AssistantTurn,
    DriverRequest,
    DriverStep,
    ToolDescriptor,
    ToolResultMsg,
    UserTurn,
)

REPO = Path(__file__).resolve().parents[2]
TEST_KEY = "test-key-not-real"


class FakeApi:
    """Scripted fake of POST /v1/messages. Rejects forced tool_choice with a 400, like the
    default model, so a driver that sent one would fail loudly."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.headers: list[dict[str, str]] = []
        self.paths: list[str] = []
        self.replies: list[tuple[int, dict[str, Any]]] = []
        self.forced_choice_rejections = 0

    def script(self, *replies: dict[str, Any], status: int = 200) -> None:
        self.replies.extend((status, r) for r in replies)


@contextmanager
def fake_api() -> Iterator[tuple[FakeApi, str]]:
    state = FakeApi()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length) or b"{}")
            state.paths.append(self.path)
            state.headers.append({k.lower(): v for k, v in self.headers.items()})
            choice = body.get("tool_choice")
            if isinstance(choice, dict) and choice.get("type") in ("any", "tool"):
                state.forced_choice_rejections += 1
                self._send(
                    400,
                    {
                        "type": "error",
                        "error": {
                            "type": "invalid_request_error",
                            "message": 'tool_choice: type "tool" and "any" are not supported '
                            "for this model.",
                        },
                    },
                )
                return
            state.requests.append(body)
            if not state.replies:
                self._send(500, {"type": "error", "error": {"type": "api_error", "message": "x"}})
                return
            status, reply = state.replies.pop(0)
            self._send(status, reply)

        def _send(self, status: int, payload: dict[str, Any]) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state, f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def message(
    content: list[dict[str, Any]],
    stop_reason: str,
    usage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": DEFAULT_MODEL,
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": usage or {"input_tokens": 11, "output_tokens": 7},
    }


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
        input_schema={
            "type": "object",
            "properties": {"passage_id": {"type": "string"}},
            "required": ["passage_id"],
            "additionalProperties": False,
        },
    ),
]
OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {"notes": {"type": "string"}},
    "required": ["notes"],
    "additionalProperties": False,
}


def request(turns: list[Any] | None = None, **kw: Any) -> DriverRequest:
    return DriverRequest(
        system="You answer from tool results only.",
        tools=TOOLS,
        turns=turns or [UserTurn(text="What is the door-open alarm delay?")],
        step_index=0,
        **kw,
    )


def driver(base_url: str, **kw: Any) -> AnthropicDriver:
    return AnthropicDriver(base_url=base_url, api_key=TEST_KEY, max_retries=0, **kw)


THINKING = {"type": "thinking", "thinking": "Plan: search first.", "signature": "c2lnLWFiYw=="}
REDACTED = {"type": "redacted_thinking", "data": "ZW5jcnlwdGVkLWJsb2I="}


def test_tool_use_then_end_turn_and_request_shape() -> None:
    with fake_api() as (api, url):
        api.script(
            message(
                [
                    {"type": "text", "text": "I will search."},
                    {
                        "type": "tool_use",
                        "id": "toolu_1",
                        "name": "search_kb",
                        "input": {"query": "door open"},
                    },
                ],
                "tool_use",
                usage={
                    "input_tokens": 5,
                    "output_tokens": 9,
                    "cache_read_input_tokens": 100,
                    "cache_creation_input_tokens": 40,
                },
            ),
            message([{"type": "text", "text": '{"notes": "done"}'}], "end_turn"),
        )
        d = driver(url)
        try:
            step1 = d.next_step(request(output_schema=OUTPUT_SCHEMA))
            assert step1.stop_reason == "tool_use"
            assert [(c.id, c.name, c.input) for c in step1.tool_calls] == [
                ("toolu_1", "search_kb", {"query": "door open"})
            ]
            assert step1.final is None
            assert step1.note == "I will search."
            assert step1.usage.input_tokens == 5
            assert step1.usage.output_tokens == 9
            assert step1.usage.cache_read_tokens == 100
            assert step1.usage.cache_write_tokens == 40

            turns = [
                UserTurn(text="Q"),
                AssistantTurn(step=step1),
                UserTurn(tool_results=[ToolResultMsg(tool_call_id="toolu_1", content="{}")]),
            ]
            step2 = d.next_step(request(turns, output_schema=OUTPUT_SCHEMA))
        finally:
            d.close()

    assert step2.final == '{"notes": "done"}'
    assert step2.stop_reason == "end_turn"
    assert step2.tool_calls == []

    assert api.paths == ["/v1/messages", "/v1/messages"]
    # the installed SDK sends the injected key as a bearer token; older ones used x-api-key
    auth = api.headers[0]
    assert TEST_KEY in (auth.get("authorization", "") + auth.get("x-api-key", ""))
    body = api.requests[0]
    assert body["model"] == DEFAULT_MODEL == "claude-opus-5-6"
    assert "tool_choice" not in body
    assert "thinking" not in body
    assert all("strict" not in t for t in body["tools"])
    assert body["output_config"] == {"format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}}
    # cache_control on the system block and on the LAST tool only (of the tools)
    assert body["system"] == [
        {
            "type": "text",
            "text": "You answer from tool results only.",
            "cache_control": {"type": "ephemeral"},
        }
    ]
    assert "cache_control" not in body["tools"][0]
    assert body["tools"][1]["cache_control"] == {"type": "ephemeral"}
    assert [t["name"] for t in body["tools"]] == ["search_kb", "read_passage"]
    # the last user message block carries the conversation breakpoint
    assert body["messages"][-1]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    # second request: assistant turn echoed, results in a user message
    msgs = api.requests[1]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[1]["content"][1]["type"] == "tool_use"


def test_default_model_override_and_no_schema_means_no_output_config() -> None:
    with fake_api() as (api, url):
        api.script(message([{"type": "text", "text": "x"}], "end_turn"))
        d = driver(url, model="claude-sonnet-5-6", effort="low")
        try:
            assert d.model == "claude-sonnet-5-6"
            d.next_step(request())
        finally:
            d.close()
    body = api.requests[0]
    assert body["model"] == "claude-sonnet-5-6"
    assert body["output_config"] == {"effort": "low"}  # no format without an output schema


def test_no_output_config_by_default_without_schema() -> None:
    with fake_api() as (api, url):
        api.script(message([{"type": "text", "text": "x"}], "end_turn"))
        d = driver(url)
        try:
            d.next_step(request())
        finally:
            d.close()
    assert "output_config" not in api.requests[0]


def test_two_parallel_tool_calls_return_in_one_user_message_with_is_error() -> None:
    with fake_api() as (api, url):
        api.script(
            message(
                [
                    {
                        "type": "tool_use",
                        "id": "toolu_a",
                        "name": "search_kb",
                        "input": {"query": "a"},
                    },
                    {
                        "type": "tool_use",
                        "id": "toolu_b",
                        "name": "read_passage",
                        "input": {"passage_id": "p_00000000"},
                    },
                ],
                "tool_use",
            ),
            message([{"type": "text", "text": "ok"}], "end_turn"),
        )
        d = driver(url)
        try:
            step = d.next_step(request())
            assert [c.id for c in step.tool_calls] == ["toolu_a", "toolu_b"]
            assert [c.name for c in step.tool_calls] == ["search_kb", "read_passage"]
            turns = [
                UserTurn(text="Q"),
                AssistantTurn(step=step),
                UserTurn(
                    tool_results=[
                        ToolResultMsg(tool_call_id="toolu_a", content='{"hits": []}'),
                        ToolResultMsg(
                            tool_call_id="toolu_b", content='{"error": "not_found"}', is_error=True
                        ),
                    ]
                ),
            ]
            d.next_step(request(turns))
        finally:
            d.close()
    msgs = api.requests[1]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]  # ONE user message
    results = msgs[2]["content"]
    assert [b["type"] for b in results] == ["tool_result", "tool_result"]
    assert [b["tool_use_id"] for b in results] == ["toolu_a", "toolu_b"]
    assert "is_error" not in results[0]
    assert results[1]["is_error"] is True
    assert results[0]["content"] == '{"hits": []}'


def test_thinking_blocks_are_echoed_byte_equal() -> None:
    wire_content: list[dict[str, Any]] = [
        copy.deepcopy(THINKING),
        copy.deepcopy(REDACTED),
        {"type": "text", "text": "Searching.", "citations": None},  # extra null key kept as is
        {"type": "tool_use", "id": "toolu_t", "name": "search_kb", "input": {"query": "z"}},
    ]
    with fake_api() as (api, url):
        api.script(
            message(copy.deepcopy(wire_content), "tool_use"),
            message([{"type": "text", "text": "done"}], "end_turn"),
        )
        d = driver(url)
        try:
            step = d.next_step(request())
            assert step.raw_content == wire_content
            assert step.note == "Searching."  # thinking text never goes into the note
            turns = [
                UserTurn(text="Q"),
                AssistantTurn(step=step),
                UserTurn(tool_results=[ToolResultMsg(tool_call_id="toolu_t", content="{}")]),
            ]
            d.next_step(request(turns))
        finally:
            d.close()
    echoed = api.requests[1]["messages"][1]["content"]
    assert echoed == wire_content
    assert json.dumps(echoed, sort_keys=True) == json.dumps(wire_content, sort_keys=True)
    assert echoed[0] == THINKING and echoed[1] == REDACTED


def test_assistant_turn_without_raw_content_is_rebuilt_without_empty_text() -> None:
    from citebase.models.agent import ToolCall

    replayed = DriverStep(
        note="",
        tool_calls=[ToolCall(id="r1", name="search_kb", input={"query": "x"})],
    )
    with fake_api() as (api, url):
        api.script(message([{"type": "text", "text": "ok"}], "end_turn"))
        d = driver(url, cache_conversation=False)
        try:
            d.next_step(
                request(
                    [
                        UserTurn(text="Q"),
                        AssistantTurn(step=replayed),
                        UserTurn(tool_results=[ToolResultMsg(tool_call_id="r1", content="{}")]),
                    ]
                )
            )
        finally:
            d.close()
    assistant = api.requests[0]["messages"][1]["content"]
    assert assistant == [
        {"type": "tool_use", "id": "r1", "name": "search_kb", "input": {"query": "x"}}
    ]
    assert "cache_control" not in json.dumps(api.requests[0]["messages"])


def test_refusal_returns_a_step_and_hides_cut_off_tool_calls() -> None:
    with fake_api() as (api, url):
        api.script(
            message(
                [
                    {"type": "text", "text": "I can't help with that."},
                    {
                        "type": "tool_use",
                        "id": "toolu_x",
                        "name": "search_kb",
                        "input": {"query": "cut"},
                    },
                ],
                "refusal",
            )
        )
        d = driver(url)
        try:
            step = d.next_step(request())
        finally:
            d.close()
    assert step.stop_reason == "refusal"
    assert step.tool_calls == []
    assert step.final is None


@pytest.mark.parametrize(
    "stop",
    ["max_tokens", "schema_enforcement_failed", "pause_turn", "model_context_window_exceeded"],
)
def test_other_stops_raise_and_never_surface_tool_calls(stop: str) -> None:
    with fake_api() as (api, url):
        api.script(
            message(
                [
                    {
                        "type": "tool_use",
                        "id": "toolu_x",
                        "name": "search_kb",
                        "input": {"query": "cut"},
                    }
                ],
                stop,
            )
        )
        d = driver(url)
        try:
            with pytest.raises(DriverError, match=stop):
                d.next_step(request())
        finally:
            d.close()


def test_end_turn_without_text_and_tool_use_without_block_raise() -> None:
    with fake_api() as (api, url):
        api.script(
            message([THINKING], "end_turn"),
            message([{"type": "text", "text": "no call"}], "tool_use"),
        )
        d = driver(url)
        try:
            with pytest.raises(DriverError, match="without any text"):
                d.next_step(request())
            with pytest.raises(DriverError, match="without a tool_use block"):
                d.next_step(request())
        finally:
            d.close()


def test_final_text_is_the_last_text_block() -> None:
    with fake_api() as (api, url):
        api.script(
            message(
                [
                    {"type": "text", "text": "preamble"},
                    THINKING,
                    {"type": "text", "text": '{"notes": "last"}'},
                ],
                "end_turn",
            )
        )
        d = driver(url)
        try:
            step = d.next_step(request())
        finally:
            d.close()
    assert step.final == '{"notes": "last"}'


def test_forced_tool_choice_is_a_400_and_the_driver_never_triggers_it() -> None:
    with fake_api() as (api, url):
        # prove the guard is live: a direct request with a forced tool_choice gets the 400
        probe = urllib.request.Request(
            url + "/v1/messages",
            data=json.dumps({"tool_choice": {"type": "any"}}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(probe, timeout=5)  # noqa: S310 (local fake server)
        assert err.value.code == 400
        err.value.close()
        assert api.forced_choice_rejections == 1

        api.script(
            message(
                [
                    {
                        "type": "tool_use",
                        "id": "toolu_1",
                        "name": "search_kb",
                        "input": {"query": "q"},
                    }
                ],
                "tool_use",
            ),
            message([{"type": "text", "text": "ok"}], "end_turn"),
        )
        d = driver(url)
        try:
            step = d.next_step(request(output_schema=OUTPUT_SCHEMA))
            d.next_step(
                request(
                    [
                        UserTurn(text="Q"),
                        AssistantTurn(step=step),
                        UserTurn(
                            tool_results=[ToolResultMsg(tool_call_id="toolu_1", content="{}")]
                        ),
                    ],
                    output_schema=OUTPUT_SCHEMA,
                )
            )
        finally:
            d.close()
        assert api.forced_choice_rejections == 1  # unchanged: the driver sent none
        assert len(api.requests) == 2
        assert all("tool_choice" not in r for r in api.requests)


def test_http_400_becomes_driver_error_without_the_key() -> None:
    with fake_api() as (api, url):
        api.script(
            {"type": "error", "error": {"type": "invalid_request_error", "message": "bad thing"}},
            status=400,
        )
        d = driver(url)
        try:
            with pytest.raises(DriverError) as err:
                d.next_step(request())
        finally:
            d.close()
    assert "400" in str(err.value) and "bad thing" in str(err.value)
    assert TEST_KEY not in str(err.value)
    assert len(api.requests) == 1  # a 400 is not retried


def test_connection_failure_becomes_driver_error() -> None:
    with fake_api() as (_api, url):
        pass  # server is stopped now, the port refuses connections
    d = driver(url, timeout=2.0)
    try:
        with pytest.raises(DriverError, match="failed"):
            d.next_step(request())
    finally:
        d.close()


def test_missing_key_becomes_driver_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    d = AnthropicDriver(base_url="http://127.0.0.1:9")
    with pytest.raises(DriverError):
        d.next_step(request())


def test_repr_does_not_show_the_key() -> None:
    assert TEST_KEY not in repr(AnthropicDriver(api_key=TEST_KEY))


def test_importing_the_module_does_not_import_the_sdk() -> None:
    code = (
        "import sys; import citebase.agent.drivers.anthropic_driver; "
        "assert 'anthropic' not in sys.modules"
    )
    res = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO,
        env={"PYTHONPATH": str(REPO / "src"), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert res.returncode == 0, res.stderr[-500:]


def test_missing_sdk_is_a_driver_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "anthropic", None)
    with pytest.raises(DriverError, match="not installed"):
        AnthropicDriver(api_key=TEST_KEY).next_step(request())
