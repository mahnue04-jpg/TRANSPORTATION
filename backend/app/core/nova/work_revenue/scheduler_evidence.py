"""Read-only owner-scoped scheduled-discovery evidence, not a hosting claim."""
from __future__ import annotations

from datetime import datetime, timezone
import json

from app.core.nova.work_revenue.models import NovaWorkSchedulerJob


def scheduler_evidence(db, *, organization_id: str, owner_user_id: str, at=None) -> dict:
    rows = db.query(NovaWorkSchedulerJob).filter(
        NovaWorkSchedulerJob.organization_id == organization_id,
        NovaWorkSchedulerJob.owner_user_id == owner_user_id,
        NovaWorkSchedulerJob.job_kind == "AUTO_DISCOVERY",
    ).order_by(NovaWorkSchedulerJob.created_at.desc()).limit(12).all()
    now = at or datetime.now(timezone.utc)
    history = []
    for row in rows:
        try:
            evidence = json.loads(row.notes or "")
        except (TypeError, ValueError):
            evidence = {}
        if not isinstance(evidence, dict) or evidence.get("version") != 1:
            evidence = {}
        updated = row.updated_at
        if updated is not None and updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        history.append({
            "period": row.period_key.removeprefix("AUTO_DISCOVERY:"),
            "status": row.status,
            "updated_at": updated.isoformat() if updated else None,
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
    return {
        "status": status,
        "scope": "CURRENT_OWNER_DATABASE",
        "production_verified": False,
        "scheduled_host_verified": False,
        "history": history,
    }
