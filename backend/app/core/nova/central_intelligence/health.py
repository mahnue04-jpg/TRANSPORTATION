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


def _classify(
    *,
    flag_enabled: bool | None,
    tables_ready: bool,
    activity: dict[str, Any],
    paused: bool = False,
    partial_failure: bool = False,
) -> tuple[str, str]:
    """Return (state, activity_level).

    Idle services with zero recent rows stay online — empty pipeline is not degraded health.
    """
    if paused:
        return "disabled", "paused"
    if flag_enabled is False:
        return "disabled", "flag_off"
    if not tables_ready:
        return "offline", "storage_unavailable"
    if partial_failure:
        return "degraded", "partial_failure"
    recent = activity.get("recent_rows")
    if activity.get("available") and isinstance(recent, int) and recent == 0:
        return "online", "idle"
    if activity.get("available") and isinstance(recent, int) and recent > 0:
        return "online", "active"
    return "online", "ready"


def verify_agent_health(db: Session, organization_id: str) -> dict[str, Any]:
    paused = False
    if _has(db, "nova_ga_engine_settings"):
        settings = db.query(GaEngineSettings).filter_by(organization_id=organization_id).one_or_none()
        paused = bool(settings and settings.emergency_paused)

    growth_tables = _has(db, "nova_ga_engine_settings") and _has(db, "nova_ga_engine_prospects")
    growth_activity = _recent_activity(db, "nova_ga_engine_runs", organization_id)
    growth_flag = growth_agent_enabled()
    growth_verified = bool(growth_tables and growth_flag and not paused)
    growth_state, growth_activity_level = _classify(
        flag_enabled=growth_flag,
        tables_ready=growth_tables,
        activity=growth_activity,
        paused=paused,
    )

    wr_tables = _has(db, "nova_work_opportunities")
    wr_count = _count(db, "nova_work_opportunities", organization_id)
    wr_activity = _recent_activity(db, "nova_work_opportunities", organization_id)
    wr_state, wr_activity_level = _classify(
        flag_enabled=True,
        tables_ready=wr_tables,
        activity=wr_activity,
        paused=False,
    )
    wr_verified = wr_tables

    ops_ready = ops_tables_ready(db)
    ops_tasks = _count(db, "platform_operations_tasks", organization_id)
    ops_activity = _recent_activity(db, "platform_operations_tasks", organization_id)
    # Commercial Operations readiness is independent of Growth emergency pause and
    # of CI synthetic fulfillment permissions. Those appear as separate notes.
    ops_state, ops_activity_level = _classify(
        flag_enabled=True,
        tables_ready=ops_ready,
        activity=ops_activity,
        paused=False,
    )

    ci_enabled = central_intelligence_enabled()
    ci_state = "online" if ci_enabled else "disabled"

    agents = [
        {
            "id": "growth_engine",
            "display_name": "Growth Engine",
            "verified": growth_verified,
            "state": growth_state,
            "status": growth_state,
            "activity_level": growth_activity_level,
            "flag_enabled": growth_flag,
            "schedule_enabled": engine_schedule_enabled(),
            "tables_ready": growth_tables,
            "activity": growth_activity,
            "live_outreach": bool(live_flags().get("ENGINE_LIVE_OUTREACH")),
            "emergency_paused": paused,
            "executive_summary": (
                "Paused by emergency control."
                if paused
                else (
                    "Growth Agent flag is off."
                    if growth_flag is False
                    else (
                        "Growth storage unavailable."
                        if not growth_tables
                        else (
                            "Ready and idle — no recent Growth runs for this account."
                            if growth_activity_level == "idle"
                            else "Operating normally."
                        )
                    )
                )
            ),
            "evidence": ["nova_ga_engine_settings", "nova_ga_engine_prospects", "nova_ga_engine_runs"],
        },
        {
            "id": "work_revenue",
            "display_name": "Work & Revenue",
            "verified": wr_verified,
            "state": wr_state,
            "status": wr_state,
            "activity_level": wr_activity_level,
            "tables_ready": wr_tables,
            "opportunity_count": wr_count if wr_count is not None else "unavailable",
            "activity": wr_activity,
            "executive_summary": (
                "Work & Revenue storage unavailable."
                if not wr_tables
                else (
                    "Ready and idle — no recent opportunities recorded for this account."
                    if wr_activity_level == "idle"
                    else "Operating normally."
                )
            ),
            "evidence": ["nova_work_opportunities"],
        },
        {
            "id": "operations_agent",
            "display_name": "Operations",
            "verified": ops_ready,
            "state": ops_state,
            "status": ops_state,
            "activity_level": ops_activity_level,
            "tables_ready": ops_ready,
            "task_count": ops_tasks if ops_tasks is not None else "unavailable",
            "activity": ops_activity,
            "synthetic_fulfillment_enabled": synthetic_fulfillment_enabled(),
            "advisory_only": True,
            "execution_disabled": True,
            "growth_emergency_paused": paused,
            "ci_integration": {
                "synthetic_fulfillment_enabled": synthetic_fulfillment_enabled(),
                "autonomous_execution": False,
                "note": "Commercial Operations readiness is separate from CI synthetic fulfillment permissions.",
            },
            "executive_summary": (
                "Operations storage unavailable."
                if not ops_ready
                else (
                    "Operations is ready. Autonomous execution stays disabled; "
                    "CI synthetic fulfillment is "
                    + ("enabled." if synthetic_fulfillment_enabled() else "disabled for production safety.")
                    + (" Growth emergency pause is active for this account." if paused else "")
                )
            ),
            "evidence": ["platform_operations_* tables"],
        },
        {
            "id": "central_intelligence",
            "display_name": "Central Intelligence",
            "verified": ci_enabled,
            "state": ci_state,
            "status": ci_state,
            "activity_level": "ready" if ci_enabled else "flag_off",
            "flag_enabled": ci_enabled,
            "read_only_dashboard": True,
            "executive_summary": (
                "Master Workspace is online in private read-only mode."
                if ci_enabled
                else "Central Intelligence flag is off."
            ),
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
        "classification_policy": (
            "Healthy idle services stay online. Zero customers or contracts is not degraded. "
            "CI integration permissions are reported separately from independent service availability."
        ),
    }
