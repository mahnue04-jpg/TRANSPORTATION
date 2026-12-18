"""Commercial sales pipeline on existing agents.

Stages: discovery, qualification, proposal, customer acceptance, payment,
fulfillment, approved reference. Duplicate buyers are rejected by fingerprint.
Follow-ups are owner tasks and never send messages. LIVE payment is refused.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.commercial_revenue.catalog import checkout_readiness, customer_offers, offer_by_id
from app.core.nova.commercial_revenue.db_models import (
    NovaCommercialFollowUp,
    NovaCommercialFulfillment,
    NovaCommercialHandoff,
    NovaCommercialOpportunity,
    NovaCommercialQuote,
)
from app.core.nova.commercial_revenue.past_performance import list_past_performance
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.payments import payment_mode

STAGES = (
    "discovery",
    "qualification",
    "proposal",
    "customer_acceptance",
    "payment",
    "fulfillment",
    "approved_reference",
)

HANDOFF_FOR_STAGE = {
    "discovery": ("growth", "work_revenue"),
    "qualification": ("work_revenue", "moneymaker"),
    "proposal": ("moneymaker", "growth"),
    "customer_acceptance": ("growth", "receptionist"),
    "payment": ("moneymaker", "operations"),
    "fulfillment": ("operations", "creative_studio"),
    "approved_reference": ("operations", "growth"),
}


class PipelineError(Exception):
    def __init__(self, message: str, *, code: str = "pipeline_error", http_status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def opportunity_fingerprint(company_name: str, offer_id: str) -> str:
    company = re.sub(r"[^a-z0-9]+", "", str(company_name or "").lower())
    offer = str(offer_id or "").strip().lower()
    if not company or not offer:
        raise PipelineError("Company and offer are required.", code="fingerprint_incomplete")
    return hashlib.sha256(f"{company}|{offer}".encode("utf-8")).hexdigest()[:32]


def _opportunity_dict(row: NovaCommercialOpportunity, *, duplicate: bool = False) -> dict[str, Any]:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "company_name": row.company_name,
        "buyer_name": row.buyer_name,
        "offer_id": row.offer_id,
        "stage": row.stage,
        "source_agent": row.source_agent,
        "need_summary": row.need_summary,
        "inbound_consent": bool(row.inbound_consent),
        "consent_kind": str(getattr(row, "consent_kind", "none") or "none"),
        "genuine_customer_record": bool(row.inbound_consent)
        and str(getattr(row, "consent_kind", "none") or "none") == "genuine",
        "payment_lane": row.payment_lane or None,
        "amount_cents": int(row.amount_cents or 0),
        "duplicate": duplicate,
        "fingerprint": row.fingerprint,
        "updated_at": row.updated_at,
    }


def _get_opportunity(db: Session, organization_id: str, opportunity_id: str) -> NovaCommercialOpportunity:
    row = (
        db.query(NovaCommercialOpportunity)
        .filter(
            NovaCommercialOpportunity.organization_id == organization_id,
            NovaCommercialOpportunity.id == opportunity_id,
        )
        .one_or_none()
    )
    if row is None:
        raise PipelineError("Opportunity not found.", code="opportunity_not_found", http_status=404)
    return row


def _record_handoff(
    db: Session,
    organization_id: str,
    opportunity: NovaCommercialOpportunity,
    *,
    from_agent: str,
    to_agent: str,
    stage: str,
    note: str,
) -> dict[str, Any]:
    existing = (
        db.query(NovaCommercialHandoff)
        .filter(
            NovaCommercialHandoff.organization_id == organization_id,
            NovaCommercialHandoff.opportunity_id == opportunity.id,
            NovaCommercialHandoff.from_agent == from_agent,
            NovaCommercialHandoff.to_agent == to_agent,
            NovaCommercialHandoff.stage == stage,
        )
        .one_or_none()
    )
    if existing is not None:
        return {
            "id": existing.id,
            "from_agent": existing.from_agent,
            "to_agent": existing.to_agent,
            "stage": existing.stage,
            "status": existing.status,
            "duplicate": True,
            "sent": False,
        }
    status = "assigned"
    if to_agent == "receptionist":
        status = "owner_task"
        note = (note + " Receptionist runtime is coordinated as an owner follow-up task; no call or message is sent.").strip()
    if to_agent == "creative_studio" and opportunity.offer_id != "creative_studio_commercial_49":
        status = "not_required"
        note = (note + " Creative Studio handoff is recorded; this offer is fulfilled by its owning agent.").strip()
    row = NovaCommercialHandoff(
        id=_id("chd"),
        organization_id=organization_id,
        opportunity_id=opportunity.id,
        from_agent=from_agent,
        to_agent=to_agent,
        stage=stage,
        status=status,
        note=note[:500],
        created_at=_now(),
    )
    db.add(row)
    db.flush()
    return {
        "id": row.id,
        "from_agent": row.from_agent,
        "to_agent": row.to_agent,
        "stage": row.stage,
        "status": row.status,
        "duplicate": False,
        "sent": False,
    }


def create_opportunity(
    db: Session,
    organization_id: str,
    *,
    company_name: str,
    offer_id: str,
    buyer_name: str = "",
    need_summary: str = "",
    source_agent: str = "growth",
) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    offer = offer_by_id(offer_id)
    if offer is None:
        raise PipelineError("Unknown commercial offer.", code="unknown_offer")
    company = str(company_name or "").strip()
    if not company:
        raise PipelineError("Company name is required.", code="company_required")
    fingerprint = opportunity_fingerprint(company, offer["offer_id"])
    existing = (
        db.query(NovaCommercialOpportunity)
        .filter(
            NovaCommercialOpportunity.organization_id == organization_id,
            NovaCommercialOpportunity.fingerprint == fingerprint,
        )
        .one_or_none()
    )
    if existing is not None:
        payload = _opportunity_dict(existing, duplicate=True)
        payload["created"] = False
        return payload
    now = _now()
    row = NovaCommercialOpportunity(
        id=_id("cop"),
        organization_id=organization_id,
        fingerprint=fingerprint,
        company_name=company[:240],
        buyer_name=str(buyer_name or "").strip()[:240],
        offer_id=offer["offer_id"],
        stage="discovery",
        source_agent=str(source_agent or "growth")[:40],
        need_summary=str(need_summary or "").strip()[:500],
        inbound_consent=False,
        payment_lane="",
        amount_cents=int(offer["price_cents"]),
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    handoff = _record_handoff(
        db,
        organization_id,
        row,
        from_agent=row.source_agent,
        to_agent="work_revenue",
        stage="discovery",
        note="Private-sector discovery handed to opportunity review.",
    )
    db.commit()
    payload = _opportunity_dict(row)
    payload["created"] = True
    payload["handoff"] = handoff
    return payload


def prepare_quote(db: Session, organization_id: str, opportunity_id: str) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    opportunity = _get_opportunity(db, organization_id, opportunity_id)
    offer = offer_by_id(opportunity.offer_id)
    if offer is None:
        raise PipelineError("Unknown commercial offer.", code="unknown_offer")
    if offer.get("live_checkout_authorized"):
        raise PipelineError(
            "Quotation preparation refuses LIVE checkout authorization in this environment.",
            code="live_quote_blocked",
            http_status=403,
        )
    existing = (
        db.query(NovaCommercialQuote)
        .filter(
            NovaCommercialQuote.organization_id == organization_id,
            NovaCommercialQuote.opportunity_id == opportunity.id,
            NovaCommercialQuote.offer_id == opportunity.offer_id,
        )
        .one_or_none()
    )
    if existing is not None:
        return {
            "id": existing.id,
            "opportunity_id": opportunity.id,
            "offer_id": existing.offer_id,
            "amount_cents": existing.amount_cents,
            "currency": existing.currency,
            "status": existing.status,
            "live_charge": False,
            "duplicate": True,
        }
    row = NovaCommercialQuote(
        id=_id("cqt"),
        organization_id=organization_id,
        opportunity_id=opportunity.id,
        offer_id=opportunity.offer_id,
        amount_cents=int(offer["price_cents"]),
        currency="usd",
        status="prepared",
        live_charge=False,
        created_at=_now(),
    )
    db.add(row)
    db.commit()
    return {
        "id": row.id,
        "opportunity_id": opportunity.id,
        "offer_id": row.offer_id,
        "amount_cents": row.amount_cents,
        "currency": row.currency,
        "status": row.status,
        "live_charge": False,
        "duplicate": False,
    }


def schedule_follow_up(
    db: Session,
    organization_id: str,
    opportunity_id: str,
    *,
    note: str,
    due_at: str = "",
) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    opportunity = _get_opportunity(db, organization_id, opportunity_id)
    existing = (
        db.query(NovaCommercialFollowUp)
        .filter(
            NovaCommercialFollowUp.organization_id == organization_id,
            NovaCommercialFollowUp.opportunity_id == opportunity.id,
            NovaCommercialFollowUp.status == "open",
        )
        .one_or_none()
    )
    if existing is not None:
        return {
            "id": existing.id,
            "opportunity_id": opportunity.id,
            "status": existing.status,
            "channel": existing.channel,
            "sent": False,
            "duplicate": True,
            "note": existing.note,
        }
    row = NovaCommercialFollowUp(
        id=_id("cfu"),
        organization_id=organization_id,
        opportunity_id=opportunity.id,
        status="open",
        channel="owner_task",
        note=str(note or "Owner follow-up").strip()[:500],
        sent=False,
        due_at=str(due_at or "")[:64],
        created_at=_now(),
    )
    db.add(row)
    db.commit()
    return {
        "id": row.id,
        "opportunity_id": opportunity.id,
        "status": row.status,
        "channel": row.channel,
        "sent": False,
        "duplicate": False,
        "note": row.note,
    }


def complete_follow_up(db: Session, organization_id: str, follow_up_id: str) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    row = (
        db.query(NovaCommercialFollowUp)
        .filter(
            NovaCommercialFollowUp.organization_id == organization_id,
            NovaCommercialFollowUp.id == follow_up_id,
        )
        .one_or_none()
    )
    if row is None:
        raise PipelineError("Follow-up not found.", code="follow_up_not_found", http_status=404)
    row.status = "done"
    row.sent = False
    db.commit()
    return {"id": row.id, "status": row.status, "sent": False, "channel": row.channel}


def assign_fulfillment(db: Session, organization_id: str, opportunity_id: str) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    opportunity = _get_opportunity(db, organization_id, opportunity_id)
    offer = offer_by_id(opportunity.offer_id)
    if offer is None:
        raise PipelineError("Unknown commercial offer.", code="unknown_offer")
    existing = (
        db.query(NovaCommercialFulfillment)
        .filter(
            NovaCommercialFulfillment.organization_id == organization_id,
            NovaCommercialFulfillment.opportunity_id == opportunity.id,
        )
        .one_or_none()
    )
    now = _now()
    if existing is not None:
        return {
            "id": existing.id,
            "opportunity_id": opportunity.id,
            "assigned_agent": existing.assigned_agent,
            "status": existing.status,
            "delivery_mode": existing.delivery_mode,
            "duplicate": True,
            "live_delivery": False,
        }
    row = NovaCommercialFulfillment(
        id=_id("cfl"),
        organization_id=organization_id,
        opportunity_id=opportunity.id,
        assigned_agent=str(offer["fulfillment_agent"]),
        status="assigned",
        delivery_mode="simulated",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    return {
        "id": row.id,
        "opportunity_id": opportunity.id,
        "assigned_agent": row.assigned_agent,
        "status": row.status,
        "delivery_mode": row.delivery_mode,
        "duplicate": False,
        "live_delivery": False,
    }


def advance_opportunity(
    db: Session,
    organization_id: str,
    opportunity_id: str,
    *,
    inbound_consent: bool = False,
    consent_kind: str = "genuine",
    payment_lane: str = "SIMULATED",
    owner_verified_reference: bool = False,
) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    opportunity = _get_opportunity(db, organization_id, opportunity_id)
    if opportunity.stage not in STAGES:
        raise PipelineError("Opportunity stage is invalid.", code="invalid_stage")
    index = STAGES.index(opportunity.stage)
    if index >= len(STAGES) - 1:
        raise PipelineError("Opportunity is already at the final stage.", code="pipeline_complete")
    nxt = STAGES[index + 1]
    if nxt == "qualification" and not str(opportunity.need_summary or "").strip():
        raise PipelineError("Qualification requires a stated buyer need.", code="need_required")
    quote = None
    follow_up = None
    fulfillment = None
    if nxt == "proposal":
        quote = prepare_quote(db, organization_id, opportunity.id)
        opportunity = _get_opportunity(db, organization_id, opportunity_id)
    if nxt == "customer_acceptance":
        if not inbound_consent:
            raise PipelineError(
                "Customer acceptance requires recorded inbound consent.",
                code="inbound_consent_required",
            )
        kind = str(consent_kind or "genuine").strip().lower()
        if kind not in {"genuine", "simulated"}:
            raise PipelineError("Consent kind must be genuine or simulated.", code="consent_kind_rejected")
        opportunity.inbound_consent = True
        opportunity.consent_kind = kind
        follow_up = schedule_follow_up(
            db,
            organization_id,
            opportunity.id,
            note="Owner reviews inbound buyer acceptance. No automatic outreach.",
        )
        opportunity = _get_opportunity(db, organization_id, opportunity_id)
    if nxt == "payment":
        lane = str(payment_lane or "").strip().upper()
        if lane == "LIVE" or payment_mode() == "LIVE":
            raise PipelineError("LIVE payment is not authorized.", code="live_payment_blocked", http_status=403)
        if lane not in {"SIMULATED", "TEST"}:
            raise PipelineError("Payment lane must be SIMULATED or TEST.", code="payment_lane_rejected")
        if not opportunity.inbound_consent:
            raise PipelineError("Payment requires prior customer acceptance.", code="acceptance_required")
        opportunity.payment_lane = lane
    if nxt == "fulfillment":
        if opportunity.payment_lane not in {"SIMULATED", "TEST"}:
            raise PipelineError("Fulfillment requires a recorded simulated or TEST payment.", code="payment_required")
        fulfillment = assign_fulfillment(db, organization_id, opportunity.id)
        opportunity = _get_opportunity(db, organization_id, opportunity_id)
        row = (
            db.query(NovaCommercialFulfillment)
            .filter(
                NovaCommercialFulfillment.organization_id == organization_id,
                NovaCommercialFulfillment.opportunity_id == opportunity.id,
            )
            .one()
        )
        row.status = "delivered_simulated"
        row.delivery_mode = "simulated"
        row.updated_at = _now()
        fulfillment = {
            "id": row.id,
            "assigned_agent": row.assigned_agent,
            "status": row.status,
            "delivery_mode": row.delivery_mode,
            "live_delivery": False,
        }
    if nxt == "approved_reference":
        if opportunity.payment_lane != "ACTUAL":
            raise PipelineError(
                "Approved references require actual-lane payment and owner verification.",
                code="reference_requires_actual",
            )
        if not owner_verified_reference:
            raise PipelineError("Owner verification is required for an approved reference.", code="owner_verification_required")
        performance = list_past_performance(db, organization_id)
        names = {
            str(item.get("customer_name") or "").strip().lower()
            for item in performance.get("records") or []
        }
        if opportunity.company_name.strip().lower() not in names:
            raise PipelineError(
                "Approved reference requires a verified past-performance record for this customer.",
                code="past_performance_required",
            )
    from_agent, to_agent = HANDOFF_FOR_STAGE[nxt]
    if nxt == "fulfillment":
        offer = offer_by_id(opportunity.offer_id) or {}
        to_agent = str(offer.get("fulfillment_agent") or to_agent)
        from_agent = "operations" if to_agent != "operations" else "moneymaker"
    handoff = _record_handoff(
        db,
        organization_id,
        opportunity,
        from_agent=from_agent,
        to_agent=to_agent,
        stage=nxt,
        note=f"Pipeline advanced to {nxt}.",
    )
    opportunity.stage = nxt
    opportunity.updated_at = _now()
    db.commit()
    payload = _opportunity_dict(opportunity)
    payload["handoff"] = handoff
    payload["quote"] = quote
    payload["follow_up"] = follow_up
    payload["fulfillment"] = fulfillment
    payload["automatic_outreach"] = False
    payload["live_charge"] = False
    return payload


def list_pipeline(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    rows = (
        db.query(NovaCommercialOpportunity)
        .filter(NovaCommercialOpportunity.organization_id == organization_id)
        .order_by(NovaCommercialOpportunity.updated_at.desc())
        .limit(100)
        .all()
    )
    followups = (
        db.query(NovaCommercialFollowUp)
        .filter(
            NovaCommercialFollowUp.organization_id == organization_id,
            NovaCommercialFollowUp.status == "open",
        )
        .count()
    )
    quotes = (
        db.query(NovaCommercialQuote)
        .filter(NovaCommercialQuote.organization_id == organization_id)
        .count()
    )
    fulfillments = (
        db.query(NovaCommercialFulfillment)
        .filter(NovaCommercialFulfillment.organization_id == organization_id)
        .count()
    )
    stage_counts = {stage: 0 for stage in STAGES}
    for row in rows:
        if row.stage in stage_counts:
            stage_counts[row.stage] += 1
    return {
        "stages": list(STAGES),
        "opportunities": [_opportunity_dict(row) for row in rows],
        "stage_counts": stage_counts,
        "open_follow_ups": int(followups),
        "quote_count": int(quotes),
        "fulfillment_count": int(fulfillments),
        "offers": customer_offers(),
        "checkout": checkout_readiness(),
        "automatic_outreach": False,
        "live_charges": False,
    }


def run_simulated_pipeline(db: Session, organization_id: str) -> dict[str, Any]:
    """Walk one fictional private buyer through fulfillment without a LIVE charge."""
    if payment_mode() == "LIVE":
        raise PipelineError("Simulated pipeline refuses LIVE Stripe mode.", code="live_mode_blocked", http_status=403)
    created = create_opportunity(
        db,
        organization_id,
        company_name="Fictional Northline Services",
        buyer_name="Jordan Hale",
        offer_id="moneymaker_website_inspection",
        need_summary="Needs a website inspection before a private-sector purchase.",
        source_agent="growth",
    )
    opportunity_id = created["id"]
    if created.get("duplicate"):
        current = _get_opportunity(db, organization_id, opportunity_id)
        if current.stage == "fulfillment":
            listed = list_pipeline(db, organization_id)
            return {
                "status": "completed",
                "duplicate_replay": True,
                "opportunity_id": opportunity_id,
                "stage": current.stage,
                "live_charge": False,
                "automatic_outreach": False,
                "approved_reference": False,
                "pipeline": listed,
            }
    advances = []
    for _ in range(5):
        current = _get_opportunity(db, organization_id, opportunity_id)
        if current.stage == "fulfillment":
            break
        advances.append(
            advance_opportunity(
                db,
                organization_id,
                opportunity_id,
                inbound_consent=True,
                consent_kind="simulated",
                payment_lane="SIMULATED",
            )
        )
    current = _get_opportunity(db, organization_id, opportunity_id)
    reference_blocked = False
    try:
        advance_opportunity(
            db,
            organization_id,
            opportunity_id,
            owner_verified_reference=True,
        )
    except PipelineError as exc:
        reference_blocked = exc.code == "reference_requires_actual"
    duplicate = create_opportunity(
        db,
        organization_id,
        company_name="Fictional Northline Services",
        offer_id="moneymaker_website_inspection",
        need_summary="Duplicate intake must not create a second opportunity.",
        source_agent="growth",
    )
    return {
        "status": "completed" if current.stage == "fulfillment" else "incomplete",
        "simulated": True,
        "live_charge": False,
        "automatic_outreach": False,
        "opportunity_id": opportunity_id,
        "stage": current.stage,
        "payment_lane": current.payment_lane,
        "advances": len(advances),
        "approved_reference": False,
        "approved_reference_blocked": reference_blocked,
        "duplicate_prevented": bool(duplicate.get("duplicate")) and duplicate.get("id") == opportunity_id,
        "actual_revenue_cents": 0,
    }
