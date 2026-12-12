"""Read-only autonomous scheduler evidence from existing Work & Revenue execution records.

Never manufactures worker heartbeats from owner dashboard refreshes.
Owner pause/resume stays separate from worker execution proof.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone


def _iso(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def build_scheduler_evidence(*, owner_control: dict, execution_rows=None):
    """Merge owner pause control with genuine execution ledger rows when present."""
    if not isinstance(owner_control, dict):
        raise ValueError("Owner control required")
    paused = owner_control.get("paused") is True
    owner_next = _iso(owner_control.get("next_run_at"))
    rows = list(execution_rows or [])
    latest = rows[0] if rows else None
    running = next((row for row in rows if row.get("status") == "RUNNING"), None)
    failed = [row for row in rows if row.get("status") == "FAILED"]
    succeeded = [row for row in rows if row.get("status") == "SUCCEEDED"]

    last_execution = None
    last_heartbeat = None
    progress = None
    failures = []
    if latest and isinstance(latest, dict):
        last_execution = {
            "job": latest.get("job"),
            "period": latest.get("period"),
            "run_id": latest.get("run_id"),
            "status": latest.get("status"),
            "started_at": _iso(latest.get("started_at")),
            "finished_at": _iso(latest.get("finished_at")),
        }
        # Worker evidence only: started/finished stamps from ledger runs.
        last_heartbeat = _iso(latest.get("finished_at") or latest.get("started_at"))
        summary = latest.get("summary") if isinstance(latest.get("summary"), dict) else None
        if summary is not None:
            progress = {
                "observed": summary.get("observed"),
                "qualified": summary.get("qualified"),
                "held": summary.get("held"),
                "errors": summary.get("errors"),
            }
    for row in failed[:5]:
        failures.append({
            "job": row.get("job"),
            "period": row.get("period"),
            "run_id": row.get("run_id"),
            "finished_at": _iso(row.get("finished_at")),
            "status": "FAILED",
        })

    enterprise_base = bool((os.getenv("NOVA_ENTERPRISE_API_BASE") or "").strip())
    enterprise_token = bool((os.getenv("NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN") or "").strip())
    return {
        "schema_version": 1,
        "dispatch_authorized": False,
        "paused": paused,
        "pause_source": "owner_ops",
        "last_heartbeat_at": last_heartbeat,
        "heartbeat_source": ("execution_ledger" if last_heartbeat else "none"),
        "last_execution": last_execution,
        "next_run_at": owner_next,
        "next_run_source": ("owner_recorded" if owner_next else "none"),
        "running": bool(running),
        "progress": progress,
        "failure_count": len(failed),
        "success_count": len(succeeded),
        "recent_failures": failures,
        "execution_records_observed": len(rows),
        "worker_activity_verified": bool(rows),
        "owner_refresh_is_not_worker_heartbeat": True,
        "enterprise_api_base_configured": enterprise_base,
        "enterprise_dashboard_connection": False,
        "enterprise_dashboard_session_verified": False,
        "enterprise_service_token_configured": enterprise_token,
        "work_revenue_scheduler_cron_id": os.getenv(
            "NOVA_WORK_REVENUE_CRON_ID", "crn-dca5uqek1f9s738t13p0"
        ),
    }
