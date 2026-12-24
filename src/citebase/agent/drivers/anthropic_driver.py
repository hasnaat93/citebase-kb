# Contract-tested against a local fake HTTP server only; NOT run against the live Anthropic API.
"""Anthropic Messages API driver (RULES, plan 3.7, AC14).

One call per model step; the repo loop owns the tool loop. Read before writing: the claude-api
skill's tool-use.md, tool-use-concepts.md and prompt-caching.md, and the installed SDK's types.

What the driver guarantees on the wire:
  * ALL tool results of one assistant turn go back in ONE user message, `tool_result` blocks
    first; a failed tool sets `is_error: true`.
  * Provider blocks (thinking, redacted_thinking, text, tool_use) are taken from the wire JSON of
    the reply (not from SDK objects) and echoed unchanged on the next request.
  * `cache_control` on the system block, on the last tool and on the last block of the last user
    message (three of the four allowed breakpoints). Tools and system are never reordered.
  * `tool_choice` is never sent (forced tool_choice is a 400 on the default model), neither is
    `thinking` (always on there) and tools are not marked `strict` (the plan's tool schemas use
    keywords that strict schemas do not accept; the loop validates inputs).
  * `output_config.format` is sent only when the request carries an output schema.

Stop reasons: `tool_use` gives tool calls; `end_turn` gives the final text (last text block);
`refusal` returns a step with stop_reason "refusal", no tool calls and no final (the loop turns
it into aborted_refusal); `max_tokens`, `schema_enforcement_failed`, `pause_turn`,
`model_context_window_exceeded`, an empty final and anything unknown raise DriverError, because
tool calls in such a reply may be cut off and must not run. `anthropic` is imported lazily.
"""

from __future__ import annotations

import copy
from typing import Any

from citebase.agent.drivers.base import DriverError
from citebase.config import DEFAULT_MODEL
from citebase.models.agent import (
    AssistantTurn,
    DriverRequest,
    DriverStep,
    ToolCall,
    ToolResultMsg,
    Usage,
    UserTurn,
)

_CACHE: dict[str, str] = {"type": "ephemeral"}
_NOTE_CHARS = 300


class AnthropicDriver:
    name = "anthropic"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        base_url: str | None = None,
        api_key: str | None = None,
        max_tokens: int = 16000,
        effort: str | None = None,
        timeout: float = 60.0,
        max_retries: int = 1,
        cache_conversation: bool = True,
    ) -> None:
        self.model = model
        self._base_url = base_url
        self._api_key = api_key
        self._max_tokens = max_tokens
        self._effort = effort
        self._timeout = timeout
        self._max_retries = max_retries
        self._cache_conversation = cache_conversation
        self._client: Any = None

    def __repr__(self) -> str:  # never show the key
        return f"AnthropicDriver(model={self.model!r}, base_url={self._base_url!r})"

    # ------------------------------------------------------------------ client
    def _get_client(self) -> Any:
        if self._client is None:
            try:
                import anthropic
            except ImportError as exc:
                raise DriverError(
                    "the anthropic package is not installed (pip install anthropic)"
                ) from exc
            try:
                self._client = anthropic.Anthropic(
                    api_key=self._api_key,
                    base_url=self._base_url,
                    timeout=self._timeout,
                    max_retries=self._max_retries,
                )
            except anthropic.AnthropicError as exc:
                raise DriverError(f"cannot create the Anthropic client: {exc}") from exc
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    # ------------------------------------------------------------------ request
    def build_body(self, request: DriverRequest) -> dict[str, Any]:
        """The exact keyword arguments of the Messages call."""
        tools: list[dict[str, Any]] = [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema}
            for t in request.tools
        ]
        if tools:
            tools[-1]["cache_control"] = dict(_CACHE)
        messages = _messages_from_turns(request)
        if self._cache_conversation and messages and messages[-1]["role"] == "user":
            last = messages[-1]["content"]
            if isinstance(last, str):
                last = [{"type": "text", "text": last}]
                messages[-1]["content"] = last
            last[-1] = {**last[-1], "cache_control": dict(_CACHE)}
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self._max_tokens,
            "system": [{"type": "text", "text": request.system, "cache_control": dict(_CACHE)}],
            "messages": messages,
        }
        if tools:
            body["tools"] = tools
        output_config: dict[str, Any] = {}
        if self._effort:
            output_config["effort"] = self._effort
        if request.output_schema is not None:
            output_config["format"] = {
                "type": "json_schema",
                "schema": copy.deepcopy(request.output_schema),
            }
        if output_config:
            body["output_config"] = output_config
        return body

    # ------------------------------------------------------------------ step
    def next_step(self, request: DriverRequest) -> DriverStep:
        client = self._get_client()
        body = self.build_body(request)
        import anthropic

        try:
            raw = client.messages.with_raw_response.create(**body)
            data = raw.json()
        except anthropic.APIStatusError as exc:
            raise DriverError(
                f"Anthropic API returned HTTP {exc.status_code}: {_short(exc.message)}"
            ) from exc
        except anthropic.APIError as exc:
            raise DriverError(f"Anthropic API call failed: {type(exc).__name__}") from exc
        except TypeError as exc:  # the SDK raises this when no credential is configured
            raise DriverError(
                "no Anthropic credential: pass api_key or set ANTHROPIC_API_KEY"
            ) from exc
        except ValueError as exc:
            raise DriverError("Anthropic API reply was not valid JSON") from exc
        if not isinstance(data, dict):
            raise DriverError("Anthropic API reply was not a JSON object")
        return _step_from_wire(data)


# ---------------------------------------------------------------------- helpers
def _short(text: object, limit: int = 300) -> str:
    s = str(text)
    return s if len(s) <= limit else s[:limit] + "..."


def _messages_from_turns(request: DriverRequest) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for turn in request.turns:
        if isinstance(turn, UserTurn):
            out.append(_user_message(turn))
        elif isinstance(turn, AssistantTurn):
            out.append({"role": "assistant", "content": _assistant_blocks(turn.step)})
    return out


def _tool_result_block(r: ToolResultMsg) -> dict[str, Any]:
    block: dict[str, Any] = {
        "type": "tool_result",
        "tool_use_id": r.tool_call_id,
        "content": r.content,
    }
    if r.is_error:
        block["is_error"] = True
    return block


def _user_message(turn: UserTurn) -> dict[str, Any]:
    if not turn.tool_results:
        return {"role": "user", "content": turn.text or ""}
    blocks: list[dict[str, Any]] = [_tool_result_block(r) for r in turn.tool_results]
    if turn.text:
        blocks.append({"type": "text", "text": turn.text})
    return {"role": "user", "content": blocks}


def _assistant_blocks(step: DriverStep) -> list[dict[str, Any]]:
    """Provider blocks unchanged when we have them; otherwise a minimal rebuild (replayed or
    claude-code steps). Never an empty text block."""
    if step.raw_content is not None:
        return copy.deepcopy(step.raw_content)
    blocks: list[dict[str, Any]] = []
    if step.final:
        blocks.append({"type": "text", "text": step.final})
    elif step.note.strip() and step.tool_calls:
        blocks.append({"type": "text", "text": step.note})
    for call in step.tool_calls:
        blocks.append({"type": "tool_use", "id": call.id, "name": call.name, "input": call.input})
    return blocks


def _usage_from_wire(data: dict[str, Any]) -> Usage:
    u = data.get("usage")
    if not isinstance(u, dict):
        return Usage()
    return Usage(
        input_tokens=int(u.get("input_tokens") or 0),
        output_tokens=int(u.get("output_tokens") or 0),
        cache_read_tokens=int(u.get("cache_read_input_tokens") or 0),
        cache_write_tokens=int(u.get("cache_creation_input_tokens") or 0),
    )


def _step_from_wire(data: dict[str, Any]) -> DriverStep:
    content = data.get("content")
    stop = data.get("stop_reason")
    if not isinstance(content, list):
        raise DriverError("Anthropic reply had no content list")
    blocks = [b for b in content if isinstance(b, dict)]
    usage = _usage_from_wire(data)
    texts = [str(b.get("text", "")) for b in blocks if b.get("type") == "text"]

    if stop == "refusal":
        # Never surface tool calls from a refused turn (they can be cut off mid-input).
        return DriverStep(usage=usage, stop_reason="refusal", raw_content=copy.deepcopy(blocks))
    if stop not in ("end_turn", "stop_sequence", "tool_use"):
        # max_tokens, schema_enforcement_failed, pause_turn, context window, unknown.
        raise DriverError(
            f"Anthropic stop_reason {stop!r}: reply discarded, no tool calls run "
            f"(input {usage.input_tokens}, output {usage.output_tokens} tokens)"
        )
    if stop == "tool_use":
        calls = [
            ToolCall(
                id=str(b.get("id", "")),
                name=str(b.get("name", "")),
                input=b["input"] if isinstance(b.get("input"), dict) else {},
            )
            for b in blocks
            if b.get("type") == "tool_use"
        ]
        if not calls:
            raise DriverError("Anthropic stop_reason tool_use without a tool_use block")
        note = " ".join(t.strip() for t in texts if t.strip())
        return DriverStep(
            note=_short(note, _NOTE_CHARS) if note else "",
            tool_calls=calls,
            usage=usage,
            stop_reason="tool_use",
            raw_content=copy.deepcopy(blocks),
        )
    final = texts[-1] if texts else ""
    if not final.strip():
        raise DriverError("Anthropic reply ended the turn without any text")
    return DriverStep(
        final=final, usage=usage, stop_reason=str(stop), raw_content=copy.deepcopy(blocks)
    )
