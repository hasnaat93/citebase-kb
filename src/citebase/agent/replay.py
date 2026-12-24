"""Honest replay (plan 4, AC16). Owner: agent-core worker.

replay_run(trace, viewer_role, ...) re-executes each recorded step's tool calls LIVE for the
viewing role through the real validators, policy and tools, compares result digests with the
recorded ones, and STOPS at the first divergence: later steps are 'not_run'. On divergence the
recorded final answer is returned only in ReplayResult.recorded_final_not_valid_here, never in
`answer`, together with the live checker verdict. Without divergence the final answer goes
through the checker for the viewing role. Viewability: viewer may open a run recorded as Y only
if groups(Y) is a subset of groups(viewer) (can_view).
"""

from __future__ import annotations

from pathlib import Path

from citebase.config import Role
from citebase.models.agent import ReplayResult, Trace


def can_view(viewer: Role, recorded: Role) -> bool:
    raise NotImplementedError


def replay_run(trace: Trace, viewer_role: Role, index_dir: Path | None = None) -> ReplayResult:
    raise NotImplementedError
