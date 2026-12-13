"""Prepare-only Central Intelligence reporting adapter.

Caller must authenticate the owner and derive scope server-side before use.
No HTTP route, credentials, cross-agent dispatch, or payment authentication.
"""
from datetime import timezone

from .commerce_growth_creative_bridge import commercial_readiness_summary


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
    # Latest snapshots only: never sum overlapping runs or label supplied
    # records as genuine buyers, unique customers, search visits or revenue.
    snapshot_jobs = {
        "buyer_review",
        "funnel_review",
        "lead_summary_review",
        "search_review",
        "revenue_review",
        "growth_audit_review",
        "growth_audit_intake",
        "growth_audit_delivery",
        "growth_creative_bridge",
        "growth_hosted_audit_delivery",
    }
    held_equals_observed = {
        "lead_summary_review",
        "revenue_review",
        "growth_audit_review",
        "growth_audit_intake",
        "growth_audit_delivery",
        "growth_creative_bridge",
        "growth_hosted_audit_delivery",
    }
    snapshots = {}
    for row in rows:
        job = row["job"]
        if job not in snapshot_jobs or job in snapshots:
            continue
        counts = row.get("summary")
        required = {"observed", "qualified", "held", "errors"}
        valid = (row["status"] == "SUCCEEDED" and isinstance(counts, dict)
                 and set(counts) == required
                 and all(type(v) is int and 0 <= v <= 9007199254740991 for v in counts.values())
                 and counts["errors"] == 0
                 and counts["qualified"] <= counts["observed"]
                 and counts["held"] <= counts["observed"]
                 and (job == "buyer_review" or counts["qualified"] == 0)
                 and (job not in held_equals_observed or counts["held"] == counts["observed"]))
        snapshots[job] = {
            "status": "RECORDED_UNVERIFIED" if valid else "UNAVAILABLE",
            "finished_at": row["finished_at"],
            "counts": {k: counts[k] for k in ("observed", "qualified", "held")} if valid else None,
        }
    intake_snapshot = snapshots.get("growth_audit_intake")
    delivery_snapshot = snapshots.get("growth_audit_delivery")
    audit_snapshot = snapshots.get("growth_audit_review")
    bridge_snapshot = snapshots.get("growth_creative_bridge")
    hosted_snapshot = snapshots.get("growth_hosted_audit_delivery")
    intake_status = intake_snapshot["status"] if intake_snapshot else "UNAVAILABLE"
    delivery_status = delivery_snapshot["status"] if delivery_snapshot else "UNAVAILABLE"
    review_status = audit_snapshot["status"] if audit_snapshot else "UNAVAILABLE"
    bridge_status = bridge_snapshot["status"] if bridge_snapshot else "UNAVAILABLE"
    hosted_status = hosted_snapshot["status"] if hosted_snapshot else "UNAVAILABLE"
    readiness = commercial_readiness_summary(
        now=now,
        intake_status=intake_status,
        delivery_status=delivery_status,
        review_status=review_status,
        bridge_status=bridge_status,
        hosted_delivery_status=hosted_status,
        acceptance_status=(
            "RECORDED_UNVERIFIED"
            if any(
                snap and snap["status"] == "RECORDED_UNVERIFIED"
                for snap in (intake_snapshot, delivery_snapshot, audit_snapshot, bridge_snapshot, hosted_snapshot)
            )
            else "UNAVAILABLE"
        ),
        stripe_mode="TEST",
    )
    return {
        "commercial_review_snapshots": snapshots,
        "growth_audit_intake_status": intake_status,
        "growth_audit_delivery_status": delivery_status,
        "growth_audit_review_status": review_status,
        "growth_creative_bridge_status": bridge_status,
        "growth_hosted_audit_delivery_status": hosted_status,
        "bridge_status": bridge_status,
        "commercial_readiness": readiness,
        "customer_acceptance_dashboard": {
            "status": "RECORDED_UNVERIFIED"
            if any(
                snap and snap["status"] == "RECORDED_UNVERIFIED"
                for snap in (intake_snapshot, delivery_snapshot, audit_snapshot, bridge_snapshot, hosted_snapshot)
            )
            else "UNAVAILABLE",
            "labels": {
                "intake": intake_status,
                "delivery": delivery_status,
                "review": review_status,
                "creative_bridge": bridge_status,
                "hosted_delivery": hosted_status,
                "creative_director": readiness.get("pipeline_labels", {}).get("creative_director")
                or bridge_status,
            },
            "creative_director_integration": readiness.get("creative_director_integration"),
            "independently_verified": False,
            "production_ready": False,
            "billing_authorized": False,
            "email_blast_authorized": False,
            "paid_generation_authorized": False,
            "note": (
                "Staging customer-acceptance summary derived from ledger snapshots. "
                "Creative Director import remains prepare-only. "
                "Not live customer or payment metrics."
            ),
        },
        "commercial_results_independently_verified": False,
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
