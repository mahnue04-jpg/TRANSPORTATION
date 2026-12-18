"""Load synthetic taxpayer fixtures from the Tax AI package."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.tax_ai.identifiers import validate_synthetic_taxpayer

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def fixtures_dir() -> Path:
    return FIXTURES_DIR


def load_fixture_file(name: str) -> Any:
    path = FIXTURES_DIR / name
    return json.loads(path.read_text(encoding="utf-8"))


def load_synthetic_taxpayers() -> list[dict[str, Any]]:
    payload = load_fixture_file("synthetic_taxpayers.json")
    taxpayers = payload.get("taxpayers") if isinstance(payload, dict) else payload
    if not isinstance(taxpayers, list):
        raise ValueError("synthetic_taxpayers.json must contain a taxpayers list")
    validated: list[dict[str, Any]] = []
    for item in taxpayers:
        checked = validate_synthetic_taxpayer(item)
        merged = dict(item)
        merged.update(checked)
        validated.append(merged)
    return validated


def get_synthetic_taxpayer(taxpayer_id: str) -> dict[str, Any]:
    wanted = str(taxpayer_id or "").strip()
    for item in load_synthetic_taxpayers():
        if item["taxpayer_id"] == wanted:
            return item
    raise KeyError(f"Unknown synthetic taxpayer: {wanted}")
