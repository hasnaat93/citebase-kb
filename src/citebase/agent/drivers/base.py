"""Driver protocol (RULES: one loop, swappable driver)."""

from __future__ import annotations

from typing import Protocol

from citebase.models.agent import DriverRequest, DriverStep


class DriverError(RuntimeError):
    """A driver could not produce a step (network, bad JSON twice, budget). The loop records it
    as aborted_driver_error."""


class Driver(Protocol):
    name: str
    model: str

    def next_step(self, request: DriverRequest) -> DriverStep: ...
