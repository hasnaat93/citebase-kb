"""Replay driver: returns the recorded DriverStep for step_index. Owner: agent-core worker.

Only the model's decisions come from the recording. Tools, validation, policy and the answer
checker still run for real in the loop that calls this driver.
"""

from __future__ import annotations

from citebase.agent.drivers.base import DriverError
from citebase.models.agent import DriverRequest, DriverStep, Trace


class ReplayDriver:
    name = "replay"

    def __init__(self, trace: Trace) -> None:
        self.model = trace.header.model
        self._trace = trace

    def next_step(self, request: DriverRequest) -> DriverStep:
        steps = self._trace.steps
        if not 0 <= request.step_index < len(steps):
            raise DriverError(f"the recording has no step {request.step_index}")
        return steps[request.step_index].decision.model_copy(deep=True)
