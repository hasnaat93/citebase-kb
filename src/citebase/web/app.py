"""Read-only HTTP API (plan 3.10). Owner: web-api worker.

Runtime imports allowed: fastapi, numpy, pydantic, the standard library and citebase modules that
do not import mcp, anthropic, pypdf, docx or reportlab (AC15).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI

from citebase.web.runs import router as runs_router


def create_app(index_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="citebase-kb", docs_url=None, redoc_url=None)
    app.include_router(runs_router, prefix="/api")
    return app


app = create_app()
