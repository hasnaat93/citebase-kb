"""Knowledge-base quality report behind the kb-quality-review skill (plan 3.8). Owner: MCP worker.

`python -m citebase.quality --role compliance --json`: conflicts, outdated documents, missing
owners, superseded documents still linked, and questions with weak retrieval. Suggestions only;
never writes into corpus/.
"""

from __future__ import annotations

from typing import Any

from citebase.config import Role


def quality_report(role: Role) -> dict[str, Any]:
    raise NotImplementedError
