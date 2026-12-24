"""A scripted driver and small builders for tests of the agent loop (not a model).

The driver returns pre-written DriverSteps in order and records every request it received, so
tests can look at what the loop sent (for example, that parallel results came back in ONE user
turn). It is labelled `scripted` everywhere, including in the fixture traces.
"""

from __future__ import annotations

import json
from typing import Any

from citebase.agent.drivers.base import DriverError
from citebase.models.agent import DriverRequest, DriverStep, ToolCall, Usage


class ScriptedDriver:
    name = "scripted"
    model = "scripted"

    def __init__(self, steps: list[DriverStep], *, repeat_last: bool = False) -> None:
        self.steps = steps
        self.repeat_last = repeat_last
        self.requests: list[DriverRequest] = []

    def next_step(self, request: DriverRequest) -> DriverStep:
        self.requests.append(request)
        index = request.step_index
        if index >= len(self.steps):
            if self.repeat_last and self.steps:
                return self.steps[-1]
            raise DriverError("the script has no further step")
        return self.steps[index]


def tool_call(call_id: str, name: str, **arguments: Any) -> ToolCall:
    return ToolCall(id=call_id, name=name, input=dict(arguments))


def calls_step(note: str, *calls: ToolCall, tokens: tuple[int, int] = (100, 20)) -> DriverStep:
    return DriverStep(
        note=note,
        tool_calls=list(calls),
        usage=Usage(input_tokens=tokens[0], output_tokens=tokens[1]),
        stop_reason="tool_use",
    )


def final_step(
    note: str, answer: dict[str, Any] | str, tokens: tuple[int, int] = (150, 60)
) -> DriverStep:
    text = answer if isinstance(answer, str) else json.dumps(answer)
    return DriverStep(
        note=note,
        final=text,
        usage=Usage(input_tokens=tokens[0], output_tokens=tokens[1]),
        stop_reason="end_turn",
    )


def sentence(text: str, passage_id: str, quote: str) -> dict[str, Any]:
    return {"text": text, "citations": [{"passage_id": passage_id, "quote": quote}]}


def answer_doc(*sentences: dict[str, Any], notes: str = "") -> dict[str, Any]:
    return {"sentences": list(sentences), "not_in_documents": False, "notes": notes}


def abstention(notes: str) -> dict[str, Any]:
    return {"sentences": [], "not_in_documents": True, "notes": notes}
