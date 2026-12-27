"""Additive execution-queue tables. Requires a restorable backup first."""

from __future__ import annotations

from sqlalchemy import inspect
from sqlalchemy.engine import Engine

from app.core.nova.execution_queue.backup import require_restorable_backup
from app.core.nova.execution_queue.models import (
    AmicorExecControl,
    AmicorExecHistory,
    AmicorExecQuota,
    AmicorExecSlot,
    AmicorExecTask,
)
from app.db.session import Base, engine as default_engine

EXECUTION_TABLES = (
    AmicorExecTask.__table__,
    AmicorExecHistory.__table__,
    AmicorExecControl.__table__,
    AmicorExecQuota.__table__,
    AmicorExecSlot.__table__,
)


def ensure_execution_queue_schema(engine: Engine | None = None, *, backup: bool = True) -> dict[str, object]:
    eng = engine or default_engine
    inspector = inspect(eng)
    existing = set(inspector.get_table_names())
    missing_before = [table.name for table in EXECUTION_TABLES if table.name not in existing]
    backup_report: dict[str, object] = {"required": False, "restorable": True, "skipped": True}
    if backup and missing_before:
        backup_report = require_restorable_backup(eng)
        backup_report["required"] = True
        backup_report["skipped"] = False
    Base.metadata.create_all(bind=eng, tables=list(EXECUTION_TABLES))
    inspector = inspect(eng)
    names = set(inspector.get_table_names())
    missing = [table.name for table in EXECUTION_TABLES if table.name not in names]
    if missing:
        raise RuntimeError(f"Execution queue schema ensure failed; missing tables: {missing}")
    return {"ok": True, "tables": [table.name for table in EXECUTION_TABLES], "backup": backup_report}
