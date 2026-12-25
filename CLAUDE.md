# citebase-kb

Permission-aware, citation-checked search over an invented company's synthetic documents. Portfolio project by Hasnat Ahmed.

## Commands (run from the repo root; the venv is `.venv`, Python 3.12)
- Setup, once: `uv sync --extra dev`. The commands below use `--no-sync` and fail until this has run.
- Type check: `uv run --no-sync mypy`
- Lint and format: `uv run --no-sync ruff check .` and `uv run --no-sync ruff format .`
- Tests: `uv run --no-sync pytest tests/unit/test_x.py` (one file), `uv run --no-sync pytest` (all; slow on a small machine)
- The package is not installed. `src` and the repo root are on the path through `pyproject.toml` (pytest) or `PYTHONPATH=src` / a `sys.path` line (scripts).

## Rules
- `role` is never a tool argument. The loop, the MCP server (`--role`) and the API bind it. A schema with a `role` field is a bug.
- The abstention phrase is `not found in the documents searched` (`citebase.config.NOT_FOUND_PHRASE`). Do not invent other wording.
- Never edit `traces/`, `corpus/out/`, `data/index/` by hand. Regenerate them with `python corpus/generate.py` (corpus), `python scripts/build_index.py --calibrate` (indexes) and `python scripts/record_run.py` (traces). Never edit a recorded model decision.
- Runtime dependencies are `fastapi` and `numpy` only. Hosted code never imports `mcp`, `anthropic`, `pypdf`, `docx` or `reportlab`.
- No personal paths, user names, keys or non-public emails in any tracked file (`tests/unit/test_scrub.py`).
- Every number in a README or UI must come from a command in this repo.
