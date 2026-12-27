"""Restorable backup of execution-queue tables before schema changes."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Connection, Engine

from app.core.nova.execution_queue.flags import backup_dir

Bind = Engine | Connection

TABLES = (
    "amicor_exec_tasks",
    "amicor_exec_history",
    "amicor_exec_control",
    "amicor_exec_quota",
    "amicor_exec_slots",
)


def _utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _connection(bind: Bind):
    if isinstance(bind, Engine):
        return bind.connect(), True
    return bind, False


def dump_tables(engine: Bind) -> dict[str, Any]:
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    payload: dict[str, Any] = {"created_at": datetime.now(timezone.utc).isoformat(), "tables": {}}
    connection, owns = _connection(engine)
    try:
        for name in TABLES:
            if name not in existing:
                payload["tables"][name] = []
                continue
            rows = connection.execute(text(f"SELECT * FROM {name}")).mappings().all()
            payload["tables"][name] = [dict(row) for row in rows]
    finally:
        if owns:
            connection.close()
    return payload


def write_backup(engine: Bind, directory: str | None = None) -> Path:
    target_dir = Path(directory or backup_dir())
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"execution_queue_{_utcnow()}.json"
    payload = dump_tables(engine)
    path.write_text(json.dumps(payload, default=str, indent=2), encoding="utf-8")
    return path


def restore_backup(engine: Bind, path: Path) -> dict[str, int]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    tables = payload.get("tables") if isinstance(payload, dict) else None
    if not isinstance(tables, dict):
        raise RuntimeError("backup is not restorable: missing tables object")
    restored: dict[str, int] = {}
    if isinstance(engine, Engine):
        ctx = engine.begin()
        connection = ctx.__enter__()
        owns = True
    else:
        ctx = None
        connection = engine
        owns = False
    try:
        inspector = inspect(engine)
        existing = set(inspector.get_table_names())
        for name in TABLES:
            rows = tables.get(name) or []
            if name not in existing:
                restored[name] = 0
                continue
            connection.execute(text(f"DELETE FROM {name}"))
            count = 0
            for row in rows:
                if not isinstance(row, dict) or not row:
                    continue
                columns = list(row.keys())
                placeholders = ", ".join(f":{col}" for col in columns)
                col_sql = ", ".join(columns)
                connection.execute(
                    text(f"INSERT INTO {name} ({col_sql}) VALUES ({placeholders})"),
                    row,
                )
                count += 1
            restored[name] = count
        if owns and ctx is not None:
            ctx.__exit__(None, None, None)
    except Exception:
        if owns and ctx is not None:
            ctx.__exit__(*__import__("sys").exc_info())
        raise
    return restored


def _prove_restore_on_sidecar(path: Path) -> dict[str, int]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    tables = payload.get("tables") if isinstance(payload, dict) else None
    if not isinstance(tables, dict):
        raise RuntimeError("backup verification failed: invalid payload")
    fd, sidecar = tempfile.mkstemp(prefix="exec_queue_restore_", suffix=".db")
    os.close(fd)
    engine = create_engine(f"sqlite:///{sidecar}")
    try:
        from app.core.nova.execution_queue.models import (
            AmicorExecControl,
            AmicorExecHistory,
            AmicorExecQuota,
            AmicorExecSlot,
            AmicorExecTask,
        )
        from app.db.session import Base

        Base.metadata.create_all(
            bind=engine,
            tables=[
                AmicorExecTask.__table__,
                AmicorExecHistory.__table__,
                AmicorExecControl.__table__,
                AmicorExecQuota.__table__,
                AmicorExecSlot.__table__,
            ],
        )
        restored = restore_backup(engine, path)
        roundtrip = dump_tables(engine)
        for name in TABLES:
            if len(roundtrip["tables"].get(name) or []) != len(tables.get(name) or []):
                raise RuntimeError(f"backup restore count mismatch for {name}")
        return restored
    finally:
        engine.dispose()
        try:
            os.unlink(sidecar)
        except OSError:
            pass


def verify_backup_restorable(engine: Bind, path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    tables = payload.get("tables") if isinstance(payload, dict) else None
    if not isinstance(tables, dict):
        raise RuntimeError("backup verification failed: invalid payload")
    restored = _prove_restore_on_sidecar(path)
    current = dump_tables(engine)
    counts = {name: len(tables.get(name) or []) for name in TABLES}
    live_counts = {name: len(current["tables"].get(name) or []) for name in TABLES}
    return {
        "path": str(path),
        "restorable": True,
        "sidecar_restored": restored,
        "backup_counts": counts,
        "live_counts": live_counts,
        "bytes": path.stat().st_size,
    }


def require_restorable_backup(engine: Bind, directory: str | None = None) -> dict[str, Any]:
    path = write_backup(engine, directory=directory)
    report = verify_backup_restorable(engine, path)
    if not report.get("restorable"):
        raise RuntimeError("execution queue backup is not restorable")
    report["required"] = True
    return report


def latest_backup(directory: str | None = None) -> Path | None:
    target_dir = Path(directory or backup_dir())
    if not target_dir.is_dir():
        return None
    files = sorted(target_dir.glob("execution_queue_*.json"))
    return files[-1] if files else None


def production_migration_blocked_without_backup() -> bool:
    env = str(os.getenv("AMICOR_ENVIRONMENT") or os.getenv("APP_ENV") or "").strip().lower()
    return env in {"production", "prod"}
