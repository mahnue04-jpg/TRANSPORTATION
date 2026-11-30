"""Verified agent/service health for Master Workspace. No assumed online status."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.flags import (
    central_intelligence_enabled,
    synthetic_fulfillment_enabled,
)
from app.core.nova.central_intelligence.fulfillment import ops_tables_ready
from app.core.nova.growth_agent.flags import engine_schedule_enabled, growth_agent_enabled, live_flags


def _has(db: Session, table: str) -> bool:
    try:
        return inspect(db.get_bind()).has_table(table)
    except Exception:
        return False


def _count(db: Session, table: str, organization_id: str) -> int | None:
    if not _has(db, table):
        return None
    try:
        from sqlalchemy import text

        row = db.execute(
            text(f"SELECT COUNT(*) FROM {table} WHERE organization_id = :org"),
            {"org": organization_id},
        ).scalar()
        return int(row or 0)
    except Exception:
        return None


def _recent_activity(db: Session, table: str, organization_id: str, *, hours: int = 72) -> dict[str, Any]:
    if not _has(db, table):
        return {"available": False, "recent_rows": None}
    try:
        from sqlalchemy import text

        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        # created_at may be naive; compare as string ISO for sqlite compatibility.
        row = db.execute(
            text(
                f"SELECT COUNT(*) FROM {table} "
                f"WHERE organization_id = :org AND created_at >= :cutoff"
            ),
            {"org": organization_id, "cutoff": cutoff.replace(tzinfo=None)},
        ).scalar()
        return {"available": True, "recent_rows": int(row or 0), "window_hours": hours}
    except Exception:
        total = _count(db, table, organization_id)
        return {"available": total is not None, "recent_rows": total, "window_hours": None}


def verify_agent_health(db: Session, organization_id: str) -> dict[str, Any]:
    """Return verified health/activity. Never marks an agent online without evidence."""
    growth_tables = _has(db, "nova_ga_engine_settings") and _has(db, "nova_ga_engine_prospects")
    growth_activity = _recent_activity(db, "nova_ga_engine_runs", organization_id)
    growth_flag = growth_agent_enabled()
    growth_verified = bool(growth_tables and growth_flag)
    growth_status = "verified_ready" if growth_verified else ("storage_missing" if not growth_tables else "flag_off")

    wr_tables = _has(db, "nova_work_opportunities")
    wr_count = _count(db, "nova_work_opportunities", organization_id)
    wr_activity = _recent_activity(db, "nova_work_opportunities", organization_id)
    wr_verified = bool(wr_tables)
    wr_status = "verified_ready" if wr_verified else "storage_missing"

    ops_ready = ops_tables_ready(db)
    ops_tasks = _count(db, "platform_operations_tasks", organization_id)
    ops_activity = _recent_activity(db, "platform_operations_tasks", organization_id)
    ops_status = "verified_ready" if ops_ready else "storage_missing"

    ci_enabled = central_intelligence_enabled()
    agents = [
        {
            "id": "growth_engine",
            "verified": growth_verified,
            "status": growth_status,
            "flag_enabled": growth_flag,
            "schedule_enabled": engine_schedule_enabled(),
            "tables_ready": growth_tables,
            "activity": growth_activity,
            "live_outreach": bool(live_flags().get("ENGINE_LIVE_OUTREACH")),
        },
        {
            "id": "work_revenue",
            "verified": wr_verified,
            "status": wr_status,
            "tables_ready": wr_tables,
            "opportunity_count": wr_count,
            "activity": wr_activity,
        },
        {
            "id": "operations_agent",
            "verified": ops_ready,
            "status": ops_status,
            "tables_ready": ops_ready,
            "task_count": ops_tasks,
            "activity": ops_activity,
            "synthetic_fulfillment_enabled": synthetic_fulfillment_enabled(),
            "advisory_only": True,
            "execution_disabled": True,
        },
        {
            "id": "central_intelligence",
            "verified": ci_enabled,
            "status": "verified_ready" if ci_enabled else "flag_off",
            "flag_enabled": ci_enabled,
            "read_only_dashboard": True,
        },
    ]
    verified_online = [item["id"] for item in agents if item["verified"]]
    return {
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "assumed_online": False,
        "agents": agents,
        "verified_online": verified_online,
        "verified_online_count": len(verified_online),
        "not_verified": [item["id"] for item in agents if not item["verified"]],
    }
