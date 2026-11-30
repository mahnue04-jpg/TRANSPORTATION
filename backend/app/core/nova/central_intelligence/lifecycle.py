"""Durable shared business opportunity lifecycle across Growth, Work & Revenue, Ops."""

from __future__ import annotations

from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.fulfillment import (
    find_existing_ops_task,
    persistent_opportunity_state,
)
from app.core.nova.growth_agent.engine_central_intelligence import shared_opportunity_id
from app.core.nova.growth_agent.models import GaEngineProposal, GaEngineProspect

LIFECYCLE_STAGES = (
    "discovery",
    "qualification",
    "customer_relationship",
    "proposal",
    "owner_approval",
    "payment_confirmation",
    "operations_assignment",
    "service_execution",
    "quality_review",
    "customer_delivery",
    "revenue_reconciliation",
)


def _stage_from_prospect(prospect: GaEngineProspect, proposal: GaEngineProposal | None, ops_task: Any) -> str:
    status = (prospect.status or "").lower()
    handoff = (proposal.handoff_status if proposal else "") or ""
    if ops_task is not None:
        if "complete" in str(getattr(ops_task, "status", "") or "").lower():
            return "customer_delivery"
        return "operations_assignment"
    if proposal and proposal.price_approved and proposal.charge:
        # Never treat as auto-charged in CI; stage is payment_confirmation pending.
        return "payment_confirmation"
    if proposal and proposal.status == "owner_approval_required":
        return "owner_approval"
    if proposal is not None:
        return "proposal"
    if status in {"qualified", "qualification_complete"}:
        return "qualification"
    if status in {"contacted", "relationship", "consented"}:
        return "customer_relationship"
    if status in {"discovered", "researched", "new"}:
        return "discovery"
    if "fulfill" in status or "operations" in status:
        return "operations_assignment"
    if "reconcil" in status:
        return "revenue_reconciliation"
    return "discovery"


def opportunity_lifecycle_row(
    db: Session,
    *,
    organization_id: str,
    prospect: GaEngineProspect,
    proposal: GaEngineProposal | None,
) -> dict[str, Any]:
    opportunity_id = prospect.fingerprint or shared_opportunity_id(
        organization_id=organization_id,
        company_name=prospect.company_name,
        opportunity_title=prospect.title,
        source_url=prospect.source_url or "",
    )
    ops_task = find_existing_ops_task(db, organization_id=organization_id, opportunity_id=opportunity_id)
    stage = _stage_from_prospect(prospect, proposal, ops_task)
    persistence = persistent_opportunity_state(
        db,
        organization_id=organization_id,
        company_name=prospect.company_name,
        opportunity_title=prospect.title,
        source_url=prospect.source_url or "",
    )
    return {
        "opportunity_id": opportunity_id,
        "prospect_id": prospect.id,
        "proposal_id": proposal.id if proposal else None,
        "company_name": prospect.company_name,
        "title": prospect.title,
        "record_kind": "simulated" if prospect.is_synthetic else "actual",
        "is_synthetic": bool(prospect.is_synthetic),
        "stage": stage,
        "stages": list(LIFECYCLE_STAGES),
        "ops_task_id": getattr(ops_task, "task_id", None) if ops_task else None,
        "persistence": persistence,
        "auto_contract_approval": False,
        "auto_customer_charge": False,
        "charge": False,
        "duplicate_keys": {
            "prospect_fingerprint": opportunity_id,
            "proposal_id": proposal.id if proposal else None,
            "ops_task_id": getattr(ops_task, "task_id", None) if ops_task else None,
        },
    }


def build_lifecycle(db: Session, organization_id: str, *, limit: int = 40) -> dict[str, Any]:
    if not inspect(db.get_bind()).has_table("nova_ga_engine_prospects"):
        return {
            "available": False,
            "stages": list(LIFECYCLE_STAGES),
            "opportunities": [],
            "pipeline_counts": {},
            "note": "Growth prospect storage unavailable",
        }
    prospects = (
        db.query(GaEngineProspect)
        .filter_by(organization_id=organization_id)
        .order_by(GaEngineProspect.created_at.desc())
        .limit(limit)
        .all()
    )
    proposals_by_prospect: dict[str, GaEngineProposal] = {}
    if inspect(db.get_bind()).has_table("nova_ga_engine_proposals"):
        for row in (
            db.query(GaEngineProposal)
            .filter_by(organization_id=organization_id)
            .order_by(GaEngineProposal.created_at.desc())
            .limit(limit * 2)
            .all()
        ):
            proposals_by_prospect.setdefault(row.prospect_id, row)

    rows = [
        opportunity_lifecycle_row(
            db,
            organization_id=organization_id,
            prospect=prospect,
            proposal=proposals_by_prospect.get(prospect.id),
        )
        for prospect in prospects
    ]
    counts: dict[str, int] = {stage: 0 for stage in LIFECYCLE_STAGES}
    for row in rows:
        counts[row["stage"]] = counts.get(row["stage"], 0) + 1
    return {
        "available": True,
        "stages": list(LIFECYCLE_STAGES),
        "opportunities": rows,
        "pipeline_counts": counts,
        "agents": ["nova_growth", "nova_work_revenue", "nova_operations"],
        "shared_opportunity_ids": True,
        "duplicate_prevention": {
            "prospects": "organization_id+fingerprint unique",
            "proposals": "one active proposal tracked per prospect in CI view",
            "assignments": "find_existing_ops_task restart recovery",
            "billing": "synthetic lane $0; real charges never initiated by CI",
            "delivery": "advisory Ops path; execution_disabled",
        },
        "never_auto_approve_contracts": True,
        "never_auto_charge_customers": True,
    }


def sales_pipeline(lifecycle: dict[str, Any]) -> dict[str, Any]:
    counts = lifecycle.get("pipeline_counts") or {}
    return {
        "available": bool(lifecycle.get("available")),
        "funnel": [
            {"stage": stage, "count": int(counts.get(stage, 0))}
            for stage in LIFECYCLE_STAGES
        ],
        "active_opportunities": len(lifecycle.get("opportunities") or []),
        "note": "Pipeline derived from Growth/WR/Ops records. Unavailable tables appear as zero with available=false.",
    }
