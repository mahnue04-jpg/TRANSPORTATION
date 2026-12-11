"""Commercial package orchestration helpers for Work & Revenue."""
from __future__ import annotations

from typing import Any

from app.core.nova.work_revenue.discovery import list_discovery_sources, run_global_discovery
from app.core.nova.work_revenue.proposals import prepare_proposal_package
from app.core.nova.work_revenue.qualifier import qualify_opportunity


def discover_qualify_and_prepare(
    *,
    organization_id: str,
    slot_index: int = 0,
    owner_facts: dict[str, Any] | None = None,
    max_prepare: int = 3,
    query: str | None = None,
) -> dict[str, Any]:
    """Run discovery adapters, qualify locally, and prepare draft proposals.

    Never submits, never contacts buyers, never invents qualifications.
    """
    discovery = run_global_discovery(
        slot_index,
        organization_id,
        query=query,
        limit_per_source=10,
        source_count=4,
    )
    qualified_rows = []
    proposals = []
    pipeline_rows = discovery.get("pipeline_opportunities") or discovery.get("opportunities") or []
    for opportunity in pipeline_rows:
        if "opportunity_title" not in opportunity and opportunity.get("title"):
            opportunity = {
                **opportunity,
                "opportunity_title": opportunity.get("title"),
                "company_name": opportunity.get("buyer_name") or opportunity.get("company_name"),
            }
        qualification = qualify_opportunity(opportunity)
        classification = qualification.get("qualification_classification")
        score = qualification.get("work_score")
        row = {
            "opportunity": opportunity,
            "qualification": qualification,
            "commercial_class": classification,
            "qualification_classification": classification,
            "score": score,
            "priority_candidate": (qualification.get("scoring") or {}).get("priority_candidate"),
            "profit_decision": (qualification.get("profit_protection") or {}).get("decision"),
        }
        qualified_rows.append(row)
        if (
            len(proposals) < max_prepare
            and classification
            in {
                "Qualified",
                "Conditionally qualified",
                "Subcontract opportunity",
                "Owner action required",
            }
            and float(score or 0) >= 6.0
        ):
            package = prepare_proposal_package(opportunity, owner_facts=owner_facts)
            package_payload = package.as_dict() if hasattr(package, "as_dict") else package
            proposals.append(
                {
                    "external_id": opportunity.get("external_id") or opportunity.get("opportunity_id"),
                    "title": opportunity.get("opportunity_title") or opportunity.get("title"),
                    "package": package_payload,
                }
            )
    return {
        "discovery": {
            "sources_selected": discovery.get("sources_selected"),
            "source_statuses": discovery.get("source_statuses"),
            "deduped_count": discovery.get("deduped_count"),
            "auto_submitted": discovery.get("auto_submitted", False),
            "buyers_contacted": discovery.get("buyers_contacted", False),
        },
        "source_inventory": list_discovery_sources(),
        "qualified": qualified_rows,
        "prepared_proposals": proposals,
        "auto_submit": False,
        "auto_contact": False,
        "verified_revenue": None,
        "notes": [
            "Qualification never uses keyword match alone as Qualified.",
            "Prepared proposals remain drafts until owner approval and permitted channel evidence.",
        ],
    }


def enterprise_dashboard_work_revenue_snapshot(summary: dict[str, Any] | None = None) -> dict[str, Any]:
    """Shape Work & Revenue fields for enterprise dashboard consumption.

    Missing values stay null/unknown. Never fabricates heartbeats or revenue.
    """
    summary = summary or {}
    scheduler = summary.get("scheduler_evidence") or {}
    return {
        "opportunities_discovered": summary.get("opportunities_discovered"),
        "opportunities_qualified": summary.get("opportunities_qualified"),
        "opportunities_rejected": summary.get("opportunities_rejected"),
        "active_buyers": summary.get("active_buyers"),
        "pending_applications": summary.get("pending_applications"),
        "confirmed_submissions": summary.get("confirmed_submissions"),
        "buyer_responses": summary.get("buyer_responses"),
        "appointments": summary.get("appointments"),
        "contract_awards": summary.get("contract_awards"),
        "active_contracts": summary.get("active_contracts"),
        "assignment_progress": summary.get("assignment_progress"),
        "completed_deliverables": summary.get("completed_deliverables"),
        "scheduler_status": scheduler.get("status"),
        "scheduler_history": scheduler.get("history") or [],
        "scheduler_heartbeat_fabricated_on_refresh": False,
        "last_execution": (scheduler.get("history") or [{}])[0].get("updated_at") if scheduler.get("history") else None,
        "next_scheduled_execution": summary.get("next_scheduled_execution")
        or scheduler.get("next_expected_at"),
        "worker_failures": summary.get("worker_failures") or scheduler.get("failure_count"),
        "verified_revenue": summary.get("verified_revenue"),
        "estimated_pipeline_value": summary.get("estimated_pipeline_value"),
        "awarded_contract_value": summary.get("awarded_contract_value"),
        "collected_revenue": summary.get("collected_revenue"),
        "profitability": summary.get("profitability"),
        "global_discovery_activity": summary.get("global_discovery_activity"),
        "production_verified": False,
    }
