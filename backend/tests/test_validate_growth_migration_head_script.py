"""Smoke test for offline Growth migration head validator script."""
from __future__ import annotations

import importlib.util
from pathlib import Path


def test_validate_growth_migration_head_script_ok():
    path = Path(__file__).resolve().parents[1] / "scripts" / "validate_growth_migration_head.py"
    spec = importlib.util.spec_from_file_location("validate_growth_migration_head", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    report = module.validate()
    assert report["ok"] is True
    assert report["hosted_claimed"] is False
    assert report["live_telephony"] is False
    assert report["revision_len"] <= 32
