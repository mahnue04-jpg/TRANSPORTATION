"""Fail-closed checks for the Growth controlled-voice Alembic revision.

Uses disposable in-memory SQLite reflection only; no Render / production DB.
Also asserts the revision id fits alembic_version.version_num VARCHAR(32).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa

REVISION_FILE = "20261206_nova_ga_voice_ctrl.py"
REVISION_ID = "20261206_nova_ga_voice_ctrl"
EXPECTED_TABLES = (
    "nova_ga_handoff_requests",
    "nova_ga_voice_agent_mappings",
    "nova_ga_voice_webhook_events",
    "nova_ga_voice_sessions",
)


def _revision():
    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / REVISION_FILE
    spec = importlib.util.spec_from_file_location("growth_voice_schema_guard", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_revision_id_fits_alembic_version_varchar32():
    assert len(REVISION_ID) <= 32
    module = _revision()
    assert module.revision == REVISION_ID
    assert len(module.revision) <= 32
    assert module.TABLES == EXPECTED_TABLES


def test_upgrade_creates_voice_tables_on_disposable_sqlite(monkeypatch):
    module = _revision()
    engine = sa.create_engine("sqlite:///:memory:")
    monkeypatch.setattr(module.op, "get_bind", lambda: engine)
    monkeypatch.setattr(module, "_production_schema_locked", lambda: False)

    created: list[str] = []

    def fake_create_table(name, *cols, **kwargs):
        created.append(name)
        table = sa.Table(name, sa.MetaData(), *cols, **kwargs)
        table.create(bind=engine)

    def fake_create_index(*args, **kwargs):
        return None

    monkeypatch.setattr(module.op, "create_table", fake_create_table)
    monkeypatch.setattr(module.op, "create_index", fake_create_index)
    module.upgrade()
    names = set(sa.inspect(engine).get_table_names())
    for table in EXPECTED_TABLES:
        assert table in names
        assert table in created
    engine.dispose()


def test_production_lock_skips_ddl(monkeypatch):
    module = _revision()
    monkeypatch.setattr(module, "_production_schema_locked", lambda: True)
    called = {"create": False}

    def boom(*args, **kwargs):
        called["create"] = True
        raise AssertionError("DDL must not run when production-locked")

    monkeypatch.setattr(module.op, "create_table", boom)
    module.upgrade()
    assert called["create"] is False
