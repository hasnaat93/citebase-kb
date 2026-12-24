"""Vercel entry point. Independent of the working directory and of how the package is installed."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from citebase.web.app import app  # noqa: E402

__all__ = ["app"]
