"""Evidence-based agent/service health. Distinguishes online/degraded/offline/disabled/unverified."""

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
from app.core.nova.growth_agent.models import GaEngineSettings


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
        return {"available": False, "recent_rows": None, "evidence": "table_missing"}
    try:
        from sqlalchemy import text

        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        row = db.execute(
            text(
                f"SELECT COUNT(*) FROM {table} "
                f"WHERE organization_id = :org AND created_at >= :cutoff"
            ),
            {"org": organization_id, "cutoff": cutoff.replace(tzinfo=None)},
        ).scalar()
        return {
            "available": True,
            "recent_rows": int(row or 0),
            "window_hours": hours,
            "evidence": "created_at_window_count",
        }
    except Exception:
        total = _count(db, table, organization_id)
        return {
            "available": total is not None,
            "recent_rows": total,
            "window_hours": None,
            "evidence": "total_count_fallback" if total is not None else "unavailable",
        }


def _classify(*, verified: bool, flag_enabled: bool | None, tables_ready: bool, activity: dict[str, Any], paused: bool = False) -> str:
    if paused:
        return "disabled"
    if flag_enabled is False:
        return "disabled"
    if not tables_ready:
        return "offline"
    if not verified:
        return "unverified"
    recent = activity.get("recent_rows")
    if activity.get("available") and isinstance(recent, int) and recent == 0:
        return "degraded"
    if verified and tables_ready:
        return "online"
    return "unverified"


def verify_agent_health(db: Session, organization_id: str) -> dict[str, Any]:
    paused = False
    if _has(db, "nova_ga_engine_settings"):
        settings = db.query(GaEngineSettings).filter_by(organization_id=organization_id).one_or_none()
        paused = bool(settings and settings.emergency_paused)

    growth_tables = _has(db, "nova_ga_engine_settings") and _has(db, "nova_ga_engine_prospects")
    growth_activity = _recent_activity(db, "nova_ga_engine_runs", organization_id)
    growth_flag = growth_agent_enabled()
    growth_verified = bool(growth_tables and growth_flag and not paused)
    growth_state = _classify(
        verified=growth_verified,
        flag_enabled=growth_flag,
        tables_ready=growth_tables,
        activity=growth_activity,
        paused=paused,
    )

    wr_tables = _has(db, "nova_work_opportunities")
    wr_count = _count(db, "nova_work_opportunities", organization_id)
    wr_activity = _recent_activity(db, "nova_work_opportunities", organization_id)
    wr_verified = bool(wr_tables)
    wr_state = _classify(
        verified=wr_verified,
        flag_enabled=True,
        tables_ready=wr_tables,
        activity=wr_activity,
        paused=False,
    )

    ops_ready = ops_tables_ready(db)
    ops_tasks = _count(db, "platform_operations_tasks", organization_id)
    ops_activity = _recent_activity(db, "platform_operations_tasks", organization_id)
    ops_state = _classify(
        verified=ops_ready,
        flag_enabled=True,
        tables_ready=ops_ready,
        activity=ops_activity,
        paused=paused,
    )

    ci_enabled = central_intelligence_enabled()
    ci_state = "online" if ci_enabled else "disabled"

    agents = [
        {
            "id": "growth_engine",
            "verified": growth_verified,
            "state": growth_state,
            "status": growth_state,
            "flag_enabled": growth_flag,
            "schedule_enabled": engine_schedule_enabled(),
            "tables_ready": growth_tables,
            "activity": growth_activity,
            "live_outreach": bool(live_flags().get("ENGINE_LIVE_OUTREACH")),
            "emergency_paused": paused,
            "evidence": ["nova_ga_engine_settings", "nova_ga_engine_prospects", "nova_ga_engine_runs"],
        },
        {
            "id": "work_revenue",
            "verified": wr_verified,
            "state": wr_state,
            "status": wr_state,
            "tables_ready": wr_tables,
            "opportunity_count": wr_count if wr_count is not None else "unavailable",
            "activity": wr_activity,
            "evidence": ["nova_work_opportunities"],
        },
        {
            "id": "operations_agent",
            "verified": ops_ready,
            "state": ops_state,
            "status": ops_state,
            "tables_ready": ops_ready,
            "task_count": ops_tasks if ops_tasks is not None else "unavailable",
            "activity": ops_activity,
            "synthetic_fulfillment_enabled": synthetic_fulfillment_enabled(),
            "advisory_only": True,
            "execution_disabled": True,
            "emergency_paused": paused,
            "evidence": ["platform_operations_* tables"],
        },
        {
            "id": "central_intelligence",
            "verified": ci_enabled,
            "state": ci_state,
            "status": ci_state,
            "flag_enabled": ci_enabled,
            "read_only_dashboard": True,
            "evidence": ["NOVA_CENTRAL_INTELLIGENCE_ENABLED"],
        },
    ]
    state_counts: dict[str, int] = {}
    for item in agents:
        state_counts[item["state"]] = state_counts.get(item["state"], 0) + 1

    verified_online = [item["id"] for item in agents if item["state"] == "online"]
    return {
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "assumed_online": False,
        "states": ["online", "degraded", "offline", "disabled", "unverified"],
        "state_counts": state_counts,
        "agents": agents,
        "verified_online": verified_online,
        "verified_online_count": len(verified_online),
        "not_verified": [item["id"] for item in agents if item["state"] != "online"],
        "emergency_paused": paused,
    }
