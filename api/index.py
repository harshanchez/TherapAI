"""Vercel Python Function entry point. It intentionally contains no secret or model weight."""

from __future__ import annotations

import sys
from pathlib import Path

project_root = Path(__file__).resolve().parents[1]
source_root = project_root / "src"
if str(source_root) not in sys.path:
    sys.path.insert(0, str(source_root))

from therapai.api.cloud import app  # noqa: E402, F401
