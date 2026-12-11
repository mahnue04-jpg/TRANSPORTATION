"""Read-only owner-scoped scheduled-discovery evidence, not a hosting claim.

Heartbeat / last-execution / failure fields come only from persisted
``NovaWorkSchedulerJob`` rows. Dashboard refresh never invents worker activity.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json

from app.core.nova.work_revenue.models import NovaWorkSchedulerJob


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


def _parse_notes(raw) -> dict:
    try:
        evidence = json.loads(raw or "")
    except (TypeError, ValueError):
        return {}
    if not isinstance(evidence, dict) or evidence.get("version") != 1:
        return {}
    return evidence


def scheduler_evidence(db, *, organization_id: str, owner_user_id: str, at=None) -> dict:
    rows = db.query(NovaWorkSchedulerJob).filter(
        NovaWorkSchedulerJob.organization_id == organization_id,
        NovaWorkSchedulerJob.owner_user_id == owner_user_id,
        NovaWorkSchedulerJob.job_kind == "AUTO_DISCOVERY",
    ).order_by(NovaWorkSchedulerJob.created_at.desc()).limit(12).all()
    now = at or datetime.now(timezone.utc)
    history = []
    for row in rows:
        evidence = _parse_notes(row.notes)
        updated = row.updated_at
        if updated is not None and updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        history.append({
            "period": row.period_key.removeprefix("AUTO_DISCOVERY:"),
            "status": row.status,
            "updated_at": _iso(updated),
            "due_at": _iso(row.due_at),
            "source_status": evidence.get("source_status"),
            "selected": evidence.get("selected"),
            "ready_for_review": evidence.get("ready_for_review"),
            "provider_counts": evidence.get("provider_counts", {}),
            "providers_failed": evidence.get("providers_failed", []),
            "rejection_counts": evidence.get("rejection_counts", {}),
        })
    latest = rows[0] if rows else None
    updated = latest.updated_at if latest else None
    if updated is not None and updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    age = (now - updated).total_seconds() if updated else None
    two_hour = bool(latest and "T" in latest.period_key.removeprefix("AUTO_DISCOVERY:"))
    # A staging marker proves a recorded execution, not a production deployment.
    status = "NO_RECORDS"
    if latest:
        if latest.status in {"RUNNING", "FAILED", "SKIPPED"}:
            status = "NEEDS_ATTENTION"
        elif age is None or age < 0 or (two_hour and age > 9000) or (not two_hour and age > 93600):
            status = "STALE_RECORD"
        else:
            status = "RECENT_RECORD"

    last_execution = None
    last_heartbeat_at = None
    if latest is not None:
        last_execution = {
            "job": latest.job_kind,
            "period": latest.period_key.removeprefix("AUTO_DISCOVERY:"),
            "run_id": latest.job_id,
            "status": latest.status,
            "started_at": _iso(latest.created_at),
            "finished_at": _iso(latest.updated_at if latest.status not in {"RUNNING"} else None),
            "due_at": _iso(latest.due_at),
        }
        # Worker evidence only: stamps already on the ledger row.
        last_heartbeat_at = _iso(latest.updated_at or latest.created_at)

    failures = [
        {
            "job": row.job_kind,
            "period": row.period_key.removeprefix("AUTO_DISCOVERY:"),
            "run_id": row.job_id,
            "finished_at": _iso(row.updated_at),
            "status": row.status,
        }
        for row in rows
        if row.status == "FAILED"
    ][:5]

    # Next execution is only reported when a future due_at already exists in DB.
    next_execution = None
    future = [
        row for row in rows
        if row.due_at is not None
        and (row.due_at if row.due_at.tzinfo else row.due_at.replace(tzinfo=timezone.utc)) > now
        and row.status in {"PREPARED", "RUNNING"}
    ]
    if future:
        nxt = min(
            future,
            key=lambda row: row.due_at if row.due_at.tzinfo else row.due_at.replace(tzinfo=timezone.utc),
        )
        next_execution = {
            "job": nxt.job_kind,
            "period": nxt.period_key.removeprefix("AUTO_DISCOVERY:"),
            "run_id": nxt.job_id,
            "status": nxt.status,
            "due_at": _iso(nxt.due_at),
            "source": "scheduler_job_ledger",
        }

    try:
        from app.core.nova.central_scheduler_evidence import build_scheduler_evidence

        execution_rows = [{
            "job": row.job_kind,
            "period": row.period_key.removeprefix("AUTO_DISCOVERY:"),
            "run_id": row.job_id,
            "status": (
                "SUCCEEDED" if row.status == "PREPARED"
                else ("RUNNING" if row.status == "RUNNING"
                      else ("FAILED" if row.status == "FAILED" else row.status))
            ),
            "started_at": row.created_at,
            "finished_at": None if row.status == "RUNNING" else row.updated_at,
            "summary": _parse_notes(row.notes) or None,
        } for row in rows]
        central = build_scheduler_evidence(
            owner_control={"paused": False, "next_run_at": (next_execution or {}).get("due_at")},
            execution_rows=execution_rows,
        )
    except Exception:
        central = {
            "last_heartbeat_at": last_heartbeat_at,
            "heartbeat_source": ("execution_ledger" if last_heartbeat_at else "none"),
            "owner_refresh_is_not_worker_heartbeat": True,
            "worker_activity_verified": bool(rows),
            "dispatch_authorized": False,
        }

    return {
        "status": status,
        "scope": "CURRENT_OWNER_DATABASE",
        "production_verified": False,
        "scheduled_host_verified": False,
        "history": history,
        "last_execution": last_execution,
        "next_execution": next_execution,
        "next_run_at": (next_execution or {}).get("due_at"),
        "next_run_source": (next_execution or {}).get("source") or "none",
        "failures": failures,
        "failure_count": len(failures),
        "last_heartbeat_at": central.get("last_heartbeat_at"),
        "heartbeat_source": central.get("heartbeat_source") or ("scheduler_job_ledger" if last_heartbeat_at else "none"),
        "owner_refresh_is_not_worker_heartbeat": True,
        "worker_activity_verified": bool(rows),
        "dispatch_authorized": False,
        "execution_records_observed": len(rows),
    }
