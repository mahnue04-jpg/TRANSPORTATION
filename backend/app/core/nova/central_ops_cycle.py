"""Independent Central Intelligence operations cycle.

Reuses the existing Commerce Growth / Work & Revenue scheduler host entry —
does not create another scheduler or database. Reviews objectives, pending work,
overdue assignments and acquisition progress. Fail-closed when paused or disabled.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from .central_assignment_dispatch import dispatch_enabled, escalate_overdue, execute_assignment
from .central_customer_acquisition import ensure_pipeline, pipeline_report
from .central_executive_engine import (
    ensure_primary_objective,
    materialize_division_assignments,
    objective_progress_from_evidence,
)


def ops_cycle_enabled(env=None) -> bool:
    source = env if env is not None else os.environ
    return (
        source.get("NOVA_CENTRAL_OPS_CYCLE_ENABLED") == "true"
        and source.get("APP_ENV") == "staging"
        and source.get("AMICOR_ENVIRONMENT") == "staging"
        and source.get("NOVA_CENTRAL_OWNER_OPS_ENABLED") == "true"
    )


def run_ops_cycle(
    store,
    *,
    organization_id: str,
    owner_user_id: str,
    env=None,
    verified_paying_customers: int | None = None,
    max_dispatch: int = 3,
) -> dict:
    """One durable operations tick. Safe to call from existing host cron."""
    source = env if env is not None else os.environ
    clock = datetime.now(timezone.utc).isoformat()
    if not ops_cycle_enabled(source):
        return {
            "status": "DISABLED",
            "generated_at": clock,
            "dispatch_authorized": False,
            "external_submission_authorized": False,
            "depends_on_chatgpt_or_cursor_open": False,
        }
    scheduler = store.get_scheduler(organization_id=organization_id)
    if scheduler.get("paused"):
        return {
            "status": "PAUSED",
            "generated_at": clock,
            "dispatch_authorized": dispatch_enabled(source),
            "external_submission_authorized": False,
            "depends_on_chatgpt_or_cursor_open": False,
        }

    objective = ensure_primary_objective(
        store, organization_id=organization_id, owner_user_id=owner_user_id,
    )
    created = materialize_division_assignments(
        store,
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        objective_id=objective["id"],
        only_missing=True,
    )
    pipeline = ensure_pipeline(
        store,
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        objective_id=objective["id"],
    )
    assignments = store.list_assignments(
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        limit=100,
    )
    overdue = []
    for row in assignments:
        if row.get("status") in {"done", "cancelled"}:
            continue
        result = escalate_overdue(
            store,
            organization_id=organization_id,
            owner_user_id=owner_user_id,
            assignment=row,
        )
        if result.get("escalated") or result.get("retried"):
            overdue.append(result)

    dispatched = []
    if dispatch_enabled(source):
        pending = [
            row for row in assignments
            if row.get("status") in {"open", "in_progress"}
            and row.get("agent_status") in {"unassigned", "queued", "failed"}
            and row.get("objective_id") == objective["id"]
        ]
        # Prefer revenue division so development never replaces revenue ops.
        pending.sort(key=lambda r: (
            0 if r.get("division") == "revenue_acquisition" else 1,
            {"urgent": 0, "high": 1, "normal": 2, "low": 3}.get(r.get("priority"), 9),
        ))
        for row in pending[: max(0, int(max_dispatch))]:
            try:
                outcome = execute_assignment(
                    store,
                    organization_id=organization_id,
                    owner_user_id=owner_user_id,
                    assignment_id=row["id"],
                    env=source,
                )
                dispatched.append({
                    "assignment_id": row["id"],
                    "executed": outcome.get("executed"),
                    "reason": outcome.get("reason"),
                    "requires_owner_authorization": outcome.get("requires_owner_authorization"),
                })
            except ValueError as exc:
                dispatched.append({
                    "assignment_id": row["id"],
                    "executed": False,
                    "reason": str(exc),
                })

    progress = objective_progress_from_evidence(
        verified_paying_customers=verified_paying_customers,
        assignments=assignments,
    )
    if progress.get("customer_status") == "completed" and objective.get("status") == "active":
        store.update_objective(
            organization_id=organization_id,
            owner_user_id=owner_user_id,
            objective_id=objective["id"],
            status="completed",
            progress_pct=100,
            completion_evidence="Verified paying customer count >= 1",
        )
        objective = store.get_objective_by_key(
            organization_id=organization_id,
            idempotency_key=objective["idempotency_key"],
        )

    acquisition = pipeline_report(
        pipeline,
        payments_verified=verified_paying_customers,
    )
    evidence = {
        "objective_id": objective["id"],
        "assignments_created": len(created),
        "overdue_actions": len(overdue),
        "dispatch_attempts": len(dispatched),
        "acquisition_stage": acquisition.get("current_stage"),
        "progress": progress,
    }
    store.record_execution_history(
        organization_id=organization_id,
        actor_user_id=owner_user_id,
        action="ops_cycle",
        detail=json.dumps(evidence, sort_keys=True)[:1000],
    )
    return {
        "status": "SUCCEEDED",
        "generated_at": clock,
        "objective": objective,
        "assignments_created": [row["id"] for row in created],
        "overdue": overdue,
        "dispatch": dispatched,
        "acquisition": acquisition,
        "progress": progress,
        "dispatch_authorized": dispatch_enabled(source),
        "external_submission_authorized": False,
        "spending_authorized": source.get("NOVA_CENTRAL_SPENDING_AUTHORIZED") == "true",
        "depends_on_chatgpt_or_cursor_open": False,
        "duplicate_protection": True,
        "restart_recovery": True,
        "reuses_existing_scheduler_host": True,
        "new_scheduler_created": False,
        "new_database_created": False,
    }


def attach_ops_cycle_to_scheduler_tick(env, *, store_factory, organization_id: str, owner_user_id: str) -> dict | None:
    """Optional hook for commerce_growth_scheduler.run_tick — no new cron required."""
    if env.get("NOVA_CENTRAL_OPS_CYCLE_ENABLED") != "true":
        return None
    store = store_factory()
    return run_ops_cycle(
        store,
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        env=env,
    )
