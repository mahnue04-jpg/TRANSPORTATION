"""Executive reports grounded in verified workspace evidence."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.health import verify_agent_health
from app.core.nova.central_intelligence.lifecycle import build_lifecycle
from app.core.nova.central_intelligence.product_registry import product_registry_snapshot
from app.core.nova.central_intelligence.revenue import financial_intelligence
from app.core.nova.central_intelligence.security import emergency_paused, list_owner_approvals
from app.core.nova.growth_agent.models import GaAuditEvent, GaEngineProposal, GaEngineRun


def executive_report(db: Session, organization_id: str) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    health = verify_agent_health(db, organization_id)
    lifecycle = build_lifecycle(db, organization_id)
    proposals = []
    if inspect(db.get_bind()).has_table("nova_ga_engine_proposals"):
        proposals = (
            db.query(GaEngineProposal)
            .filter_by(organization_id=organization_id)
            .order_by(GaEngineProposal.created_at.desc())
            .limit(40)
            .all()
        )
    finance = financial_intelligence(db, organization_id, proposals=proposals)
    registry = product_registry_snapshot(db=db, organization_id=organization_id)
    approvals = list_owner_approvals(db, organization_id, limit=20)

    failures: list[dict[str, Any]] = []
    completed: list[dict[str, Any]] = []
    if inspect(db.get_bind()).has_table("nova_ga_engine_runs"):
        runs = (
            db.query(GaEngineRun)
            .filter_by(organization_id=organization_id)
            .order_by(GaEngineRun.created_at.desc())
            .limit(20)
            .all()
        )
        for run in runs:
            item = {
                "run_id": run.id,
                "status": run.status,
                "error_code": getattr(run, "error_code", None),
                "created_at": run.created_at.isoformat() if run.created_at else None,
            }
            if (run.status or "").lower() in {"failed", "error"} or getattr(run, "error_code", None):
                failures.append(item)
            else:
                completed.append(item)

    recent_audits = []
    if inspect(db.get_bind()).has_table("nova_ga_audit_events"):
        recent_audits = [
            {
                "action": row.action,
                "summary": row.summary,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in (
                db.query(GaAuditEvent)
                .filter_by(organization_id=organization_id)
                .order_by(GaAuditEvent.created_at.desc())
                .limit(15)
                .all()
            )
        ]

    pending_decisions = [
        item for item in approvals if not item.get("consumed")
    ] + [
        {
            "kind": "proposal",
            "id": row.id,
            "status": row.status,
            "charge": row.charge,
        }
        for row in proposals
        if row.status == "owner_approval_required"
    ]

    return {
        "generated_at_utc": now,
        "organization_id": organization_id,
        "emergency_paused": emergency_paused(db, organization_id),
        "completed_work": {
            "engine_runs": completed[:10],
            "count": len(completed),
        },
        "failures": {
            "engine_runs": failures[:10],
            "count": len(failures),
        },
        "pending_decisions": {
            "items": pending_decisions[:20],
            "count": len(pending_decisions),
        },
        "business_opportunities": {
            "active": lifecycle.get("pipeline_counts"),
            "total": len(lifecycle.get("opportunities") or []),
            "available": lifecycle.get("available"),
        },
        "revenue": {
            "real_authorized_usd": finance["real"]["authorized_total_usd"],
            "pending_usd": finance.get("pending", {}).get("total_usd"),
            "synthetic_usd": finance["synthetic"]["actual_charge_usd"],
            "lanes_separated": True,
            "unavailable": finance.get("unavailable"),
        },
        "product_readiness": {
            "count": registry["count"],
            "by_connection": registry.get("by_connection"),
            "independent_usable": True,
        },
        "agent_health": {
            "states": health.get("state_counts"),
            "verified_online": health.get("verified_online"),
            "evidence_at": health.get("verified_at_utc"),
            "assumed_online": False,
        },
        "supporting_evidence": {
            "recent_audits": recent_audits,
            "health_agents": health.get("agents"),
        },
        "charge": False,
        "live_email": False,
    }
