#!/usr/bin/env python3
"""Offline Growth Alembic head validation (no Render / production DB).

Prints JSON with revision id length, expected voice tables, and production-lock
behavior. Exit 0 only when checks pass. Never prints secrets.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[1]
REVISION_FILE = ROOT / "migrations" / "versions" / "20261206_nova_ga_voice_ctrl.py"
REVISION_ID = "20261206_nova_ga_voice_ctrl"
EXPECTED_TABLES = (
    "nova_ga_handoff_requests",
    "nova_ga_voice_agent_mappings",
    "nova_ga_voice_webhook_events",
    "nova_ga_voice_sessions",
)


def _load():
    spec = importlib.util.spec_from_file_location("ga_voice_rev", REVISION_FILE)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def validate() -> dict:
    errors: list[str] = []
    if not REVISION_FILE.is_file():
        return {"ok": False, "errors": ["revision_file_missing"], "hosted_claimed": False}

    module = _load()
    if module.revision != REVISION_ID:
        errors.append("revision_mismatch")
    if len(module.revision) > 32:
        errors.append("revision_id_exceeds_varchar32")
    if tuple(module.TABLES) != EXPECTED_TABLES:
        errors.append("tables_mismatch")

    # Disposable upgrade
    engine = sa.create_engine("sqlite:///:memory:")
    created: list[str] = []

    def fake_create_table(name, *cols, **kwargs):
        created.append(name)
        table = sa.Table(name, sa.MetaData(), *cols, **kwargs)
        table.create(bind=engine)

    # Monkeypatch via attribute set on module.op if present
    original_bind = getattr(module.op, "get_bind", None)
    original_create = getattr(module.op, "create_table", None)
    original_index = getattr(module.op, "create_index", None)
    original_lock = getattr(module, "_production_schema_locked", None)
    try:
        module.op.get_bind = lambda: engine  # type: ignore[method-assign]
        module.op.create_table = fake_create_table  # type: ignore[method-assign]
        module.op.create_index = lambda *a, **k: None  # type: ignore[method-assign]
        module._production_schema_locked = lambda: False  # type: ignore[assignment]
        module.upgrade()
        names = set(sa.inspect(engine).get_table_names())
        for table in EXPECTED_TABLES:
            if table not in names:
                errors.append(f"missing_table:{table}")

        # Production lock must skip DDL
        locked_called = {"create": False}

        def boom(*a, **k):
            locked_called["create"] = True
            raise AssertionError("DDL under production lock")

        module.op.create_table = boom  # type: ignore[method-assign]
        module._production_schema_locked = lambda: True  # type: ignore[assignment]
        module.upgrade()
        if locked_called["create"]:
            errors.append("production_lock_failed")
    finally:
        if original_bind is not None:
            module.op.get_bind = original_bind  # type: ignore[method-assign]
        if original_create is not None:
            module.op.create_table = original_create  # type: ignore[method-assign]
        if original_index is not None:
            module.op.create_index = original_index  # type: ignore[method-assign]
        if original_lock is not None:
            module._production_schema_locked = original_lock  # type: ignore[assignment]
        engine.dispose()

    return {
        "ok": not errors,
        "revision": REVISION_ID,
        "revision_len": len(REVISION_ID),
        "tables": list(EXPECTED_TABLES),
        "errors": errors,
        "hosted_claimed": False,
        "live_telephony": False,
    }


def main() -> int:
    report = validate()
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
