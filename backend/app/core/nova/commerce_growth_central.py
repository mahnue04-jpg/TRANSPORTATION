"""Prepare-only Central Intelligence reporting adapter.

Caller must authenticate the owner and derive scope server-side before use.
No HTTP route, credentials, cross-agent dispatch, or payment authentication.
"""
from datetime import datetime, timezone

def central_growth_summary(ledger, *, authorized_scope, now, limit=20):
    if not isinstance(authorized_scope, str) or not authorized_scope.strip():
        raise ValueError("Authenticated scope required")
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware time required")
    rows = ledger.recent(scope=authorized_scope, limit=limit)
    statuses = {"RUNNING": 0, "SUCCEEDED": 0, "FAILED": 0}
    jobs = {}
    for row in rows:
        status = row["status"]
        if status not in statuses:
            raise ValueError("Unknown execution status")
        statuses[status] += 1
        job = row["job"]
        if job not in jobs:
            jobs[job] = {
                "job": job, "status": status, "started_at": row["started_at"],
                "finished_at": row["finished_at"],
            }
    return {
        "schema_version": 1,
        "department": "commerce_growth_revenue",
        "generated_at": now.astimezone(timezone.utc).isoformat(),
        "mode": "read_only_staging_ledger",
        "execution_counts": statuses,
        "recent_record_count": len(rows),
        "latest_job_records": sorted(jobs.values(), key=lambda row: row["job"]),
        "live_activity_verified": False,
        "payment_verification_performed": False,
        "scheduler_activation_verified": False,
        "external_actions_authorized": False,
        "owner_authentication_performed": False,
        "production_ready": False,
    }
