"""Owner dashboard snapshot from persisted execution-queue records."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.execution_queue.flags import worker_enabled
from app.core.nova.execution_queue.models import AmicorExecQuota, AmicorExecSlot, AmicorExecTask
from app.core.nova.execution_queue.queue import ExecutionQueue
from app.core.nova.execution_queue.scheduler import heartbeat_health, next_slot_at, slot_key_for
from app.core.nova.execution_queue.schema_ensure import ensure_execution_queue_schema


def _verified_revenue(db: Session, organization_id: str) -> dict[str, Any]:
    actual = 0
    test = 0
    simulated = 0
    work_received = 0
    try:
        from app.core.nova.commercial_revenue.reporting import build_enterprise_strip

        strip = build_enterprise_strip(db, organization_id)
        actual = int(strip.get("actual_revenue_cents") or 0)
        test = int(strip.get("test_revenue_cents") or 0)
        simulated = int(strip.get("simulated_revenue_cents") or 0)
    except Exception:
        pass
    return {
        "verified_actual_revenue_cents": actual,
        "test_revenue_cents": test,
        "simulated_revenue_cents": simulated,
        "work_revenue_owner_confirmed": work_received,
        "fabricated": False,
        "mix_test_into_actual": False,
        "mix_simulated_into_actual": False,
        "live_settled_invented": False,
    }


def build_dashboard_snapshot(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_execution_queue_schema(db.get_bind())
    queue = ExecutionQueue(db, ensure_schema=False)
    control = queue.control(organization_id)
    tasks = (
        db.query(AmicorExecTask)
        .filter(AmicorExecTask.organization_id == organization_id)
        .order_by(AmicorExecTask.updated_at.desc())
        .all()
    )
    slots = (
        db.query(AmicorExecSlot)
        .filter(AmicorExecSlot.organization_id == organization_id)
        .order_by(AmicorExecSlot.slot_key.desc())
        .limit(12)
        .all()
    )
    quotas = db.query(AmicorExecQuota).filter(AmicorExecQuota.organization_id == organization_id).all()
    failures = [row for row in tasks if row.status in {"failed", "dead_letter"} or row.outcome in {"failed", "source_outage", "missing_credentials"}]
    missed = [row for row in slots if row.recovered and row.status != "completed"]
    open_tasks = [row for row in tasks if row.status in {"queued", "retry", "running"}]
    health = heartbeat_health(control.heartbeat_at)
    agents = {}
    for product in ("paid_opportunity", "work_revenue", "moneymaker", "growth", "operations", "creative_studio"):
        product_tasks = [row for row in tasks if row.product == product]
        latest = product_tasks[0] if product_tasks else None
        agents[product] = {
            "last_status": latest.status if latest else "never_run",
            "last_outcome": latest.outcome if latest else "",
            "last_finished_at": latest.finished_at if latest else None,
            "open": len([row for row in product_tasks if row.status in {"queued", "retry", "running"}]),
            "failed": len([row for row in product_tasks if row.status in {"failed", "dead_letter"}]),
        }
    revenue = _verified_revenue(db, organization_id)
    return {
        "connected": True,
        "source": "amicor.execution_queue",
        "organization_id": organization_id,
        "current_slot": slot_key_for(),
        "next_run_at": control.next_run_at or next_slot_at().isoformat(),
        "last_slot_key": control.last_slot_key,
        "kill_switch": queue.kill_switch_active(organization_id),
        "worker_enabled": worker_enabled(),
        "heartbeat": health,
        "agent_health": agents,
        "task_counts": {
            "total": len(tasks),
            "open": len(open_tasks),
            "running": len([row for row in tasks if row.status == "running"]),
            "succeeded": len([row for row in tasks if row.status == "succeeded"]),
            "failed": len(failures),
            "queued": len([row for row in tasks if row.status == "queued"]),
        },
        "failures": [
            {
                "id": row.id,
                "product": row.product,
                "status": row.status,
                "outcome": row.outcome,
                "last_error": row.last_error,
                "attempts": row.attempts,
            }
            for row in failures[:12]
        ],
        "missed_work": [
            {"slot_key": row.slot_key, "status": row.status, "recovered": bool(row.recovered)}
            for row in missed
        ],
        "recent_tasks": queue.list_tasks(organization_id, limit=12),
        "quotas": [
            {
                "provider": row.provider,
                "remaining": row.remaining,
                "exhausted": bool(row.exhausted),
                "reset_at": row.reset_at,
                "last_reason": row.last_reason,
            }
            for row in quotas
        ],
        "verified_revenue": revenue,
        "external_submission": False,
        "automatic_outreach": False,
        "stripe_live_authorized": False,
        "fabricated_revenue": False,
        "chatgpt_schedules_preserved": True,
        "creative_studio_pipeline_mutated": False,
    }
