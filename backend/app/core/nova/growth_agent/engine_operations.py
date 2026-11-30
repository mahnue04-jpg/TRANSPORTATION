"""Owner-approved fulfillment handoff prep for Nova Operations Agent.

Connects qualified Growth opportunities to Operations using the shared
opportunity identifier. Creates no Ops tasks by default; records a prepared
fulfillment package and Growth audit. Live email stays off.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from app.core.nova.growth_agent.engine_central_intelligence import prepare_coordination
from app.core.nova.growth_agent.models import GaEngineProposal, GaEngineProspect


def prepare_fulfillment(
    engine,
    org_id: str,
    *,
    prospect_id: str,
    now: datetime,
    actor_user_id: str | None,
    owner_approved: bool = True,
) -> dict[str, Any]:
    """Prepare Operations Agent fulfillment for an owner-approved prospect."""
    settings = engine.settings_for(org_id)
    if settings.emergency_paused:
        return {
            "status": "paused",
            "prospect_id": prospect_id,
            "operations_connected": False,
            "live_email": False,
            "charge": False,
        }
    if not owner_approved:
        return {
            "status": "owner_approval_required",
            "prospect_id": prospect_id,
            "operations_connected": False,
            "live_email": False,
            "charge": False,
        }

    prospect = (
        engine.db.query(GaEngineProspect)
        .filter_by(organization_id=org_id, id=prospect_id)
        .one_or_none()
    )
    if prospect is None:
        return {
            "status": "prospect_missing",
            "prospect_id": prospect_id,
            "operations_connected": False,
            "live_email": False,
            "charge": False,
        }

    package = prepare_coordination(
        organization_id=org_id,
        prospect_id=prospect.id,
        company_name=prospect.company_name,
        opportunity_title=prospect.title,
        source_url=prospect.source_url or "",
        stage="owner_approved_fulfillment_ready",
    )
    handoff_ref = f"ops-fulfill-{uuid4().hex[:12]}"
    package["handoff_ref"] = handoff_ref
    package["operations_agent"] = "nova_operations_agent"
    package["service_fulfillment"] = "prepared"
    package["messages_sent"] = False

    proposals = (
        engine.db.query(GaEngineProposal)
        .filter_by(organization_id=org_id, prospect_id=prospect.id)
        .all()
    )
    for proposal in proposals:
        proposal.handoff_status = "operations_fulfillment_prepared"

    prospect.status = "operations_prepared"
    prospect.updated_at = now.replace(tzinfo=None) if now.tzinfo else now

    engine.svc.audit(
        org_id,
        action="growth.engine.operations_fulfillment_prepared",
        entity_type="engine_prospect",
        entity_id=prospect.id,
        actor_user_id=actor_user_id,
        summary="Operations Agent fulfillment prepared",
        payload={
            **package,
            "company": prospect.company_name,
            "title": prospect.title,
        },
    )
    engine.db.flush()
    return {
        "status": "prepared",
        "prospect_id": prospect.id,
        "opportunity_id": package["opportunity_id"],
        "fingerprint": package["fingerprint"],
        "handoff_ref": handoff_ref,
        "correlation_id": package["correlation_id"],
        "operations_connected": True,
        "operations_agent": "nova_operations_agent",
        "service_fulfillment": "prepared",
        "autonomous_execution": False,
        "live_email": False,
        "messages_sent": False,
        "charge": False,
        "enterprise_issue_593": "deferred",
    }
