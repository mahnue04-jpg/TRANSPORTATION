"""Resolve the repository root so backend code can import the tested pilot."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[5]
GROWTH_PROSPECT_POLICY = (
    REPO_ROOT / "apps" / "nova-growth-customer-pilot" / "lib" / "prospect-policy.js"
)


def ensure_repo_root_on_path() -> Path:
    root = str(REPO_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    return REPO_ROOT
