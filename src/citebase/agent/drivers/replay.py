"""Replay driver: returns the recorded DriverStep for step_index. Owner: agent-core worker."""

from __future__ import annotations

from citebase.models.agent import DriverRequest, DriverStep, Trace


class ReplayDriver:
    name = "replay"

    def __init__(self, trace: Trace) -> None:
        self.model = trace.header.model
        self._trace = trace

    def next_step(self, request: DriverRequest) -> DriverStep:
        raise NotImplementedError
