"""Proposal preparation, pipeline readiness, and teaming records.

Preparation never sends a proposal or enables LIVE sales.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.commercial_revenue.catalog import offer_by_id
from app.core.nova.commercial_revenue.db_models import (
    NovaCommercialOpportunity,
    NovaCommercialProposal,
    NovaCommercialTeaming,
)
from app.core.nova.commercial_revenue.market_discovery import REJECT_TOKENS
from app.core.nova.commercial_revenue.pipeline import STAGES, PipelineError, list_pipeline
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.commercial_revenue.service_catalog import SERVICE_DETAILS

TEAMING_ROLES = ("prime", "subcontractor", "teaming")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def prepare_proposal(
    db: Session,
    organization_id: str,
    opportunity_id: str,
    *,
    deadline: str = "",
    responsibilities: list[str] | None = None,
) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    opportunity = (
        db.query(NovaCommercialOpportunity)
        .filter(
            NovaCommercialOpportunity.organization_id == organization_id,
            NovaCommercialOpportunity.id == opportunity_id,
        )
        .one_or_none()
    )
    if opportunity is None:
        raise PipelineError("Opportunity not found.", code="opportunity_not_found", http_status=404)
    offer = offer_by_id(opportunity.offer_id)
    if offer is None:
        raise PipelineError("Unknown commercial offer.", code="unknown_offer")
    existing = (
        db.query(NovaCommercialProposal)
        .filter(
            NovaCommercialProposal.organization_id == organization_id,
            NovaCommercialProposal.opportunity_id == opportunity.id,
        )
        .one_or_none()
    )
    if existing is not None:
        return _proposal_dict(existing, duplicate=True)
    detail = SERVICE_DETAILS.get(opportunity.offer_id, {})
    qualifications = [
        "Buyer need recorded",
        "Offer is in the commercial catalog",
        "LIVE sales remain disabled",
        "Inbound consent required before customer acceptance",
    ]
    assigned = responsibilities or [
        f"Growth prepares the buyer record for {opportunity.company_name}",
        f"{offer['fulfillment_agent']} prepares the deliverable after acceptance",
        "Owner reviews the proposal before any delivery",
    ]
    draft = (
        f"Proposal for {opportunity.company_name}: {offer['name']}. "
        f"Price: {'custom quotation' if not offer['price_cents'] else '$' + format(offer['price_cents'] / 100, '.2f')}. "
        f"Turnaround: {detail.get('turnaround') or 'confirmed during owner review'}. "
        "This draft is not sent."
    )
    row = NovaCommercialProposal(
        id=_id("cpr"),
        organization_id=organization_id,
        opportunity_id=opportunity.id,
        offer_id=opportunity.offer_id,
        qualification_json=json.dumps(qualifications),
        responsibilities_json=json.dumps(assigned),
        deadline=str(deadline or "")[:64],
        draft=draft,
        status="prepared",
        sent=False,
        created_at=_now(),
    )
    db.add(row)
    db.commit()
    return _proposal_dict(row, duplicate=False)


def _proposal_dict(row: NovaCommercialProposal, *, duplicate: bool) -> dict[str, Any]:
    return {
        "id": row.id,
        "opportunity_id": row.opportunity_id,
        "offer_id": row.offer_id,
        "qualification_requirements": json.loads(row.qualification_json or "[]"),
        "responsibilities": json.loads(row.responsibilities_json or "[]"),
        "deadline": row.deadline or None,
        "draft": row.draft,
        "status": row.status,
        "sent": False,
        "live_charge": False,
        "duplicate": duplicate,
    }


def pipeline_readiness(db: Session, organization_id: str) -> dict[str, Any]:
    pipeline = list_pipeline(db, organization_id)
    ensure_nova_commercial_revenue_schema(db.get_bind())
    proposals = (
        db.query(NovaCommercialProposal)
        .filter(NovaCommercialProposal.organization_id == organization_id)
        .all()
    )
    by_opp = {row.opportunity_id: row for row in proposals}
    items = []
    for opportunity in pipeline.get("opportunities") or []:
        proposal = by_opp.get(opportunity["id"])
        stage = opportunity["stage"]
        items.append(
            {
                "opportunity_id": opportunity["id"],
                "company_name": opportunity["company_name"],
                "stage": stage,
                "through_customer_acceptance": stage in STAGES and STAGES.index(stage) >= STAGES.index("customer_acceptance"),
                "proposal_prepared": proposal is not None,
                "proposal_sent": False,
                "deadline": proposal.deadline if proposal is not None else None,
                "inbound_consent": opportunity.get("inbound_consent"),
            }
        )
    return {
        "stages": list(STAGES),
        "customer_acceptance_stage": "customer_acceptance",
        "items": items,
        "proposal_count": len(proposals),
        "live_sales_enabled": False,
        "automatic_outreach": False,
    }


def record_teaming(
    db: Session,
    organization_id: str,
    *,
    role: str,
    partner_name: str,
    title: str,
    source: str = "owner_supplied",
    source_url: str = "",
    deadline: str = "",
    notes: str = "",
) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    cleaned_role = str(role or "").strip().lower()
    if cleaned_role not in TEAMING_ROLES:
        raise PipelineError("Teaming role must be prime, subcontractor, or teaming.", code="teaming_role_invalid")
    blob = f"{title} {notes} {partner_name}".lower()
    if any(token in blob for token in REJECT_TOKENS):
        raise PipelineError("Application-fee opportunities are rejected.", code="application_fee_rejected")
    row = NovaCommercialTeaming(
        id=_id("ctm"),
        organization_id=organization_id,
        role=cleaned_role,
        partner_name=str(partner_name or "").strip()[:240],
        title=str(title or "").strip()[:240],
        source=str(source or "owner_supplied")[:80],
        source_url=str(source_url or "")[:800],
        deadline=str(deadline or "")[:64],
        status="tracked",
        notes=str(notes or "")[:500],
        created_at=_now(),
    )
    if not row.partner_name or not row.title:
        raise PipelineError("Partner name and title are required.", code="teaming_incomplete")
    db.add(row)
    db.commit()
    return _teaming_dict(row)


def list_teaming(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    rows = (
        db.query(NovaCommercialTeaming)
        .filter(NovaCommercialTeaming.organization_id == organization_id)
        .all()
    )
    return {
        "roles": list(TEAMING_ROLES),
        "items": [_teaming_dict(row) for row in rows],
        "count": len(rows),
        "outreach_sent": False,
        "live_sales_enabled": False,
    }


def _teaming_dict(row: NovaCommercialTeaming) -> dict[str, Any]:
    return {
        "id": row.id,
        "role": row.role,
        "partner_name": row.partner_name,
        "title": row.title,
        "source": row.source,
        "source_url": row.source_url,
        "deadline": row.deadline or None,
        "status": row.status,
        "notes": row.notes,
    }
