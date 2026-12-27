"""Growth-linked customer acquisition records. Outreach stays owner-gated."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.commercial_revenue.catalog import customer_offers
from app.core.nova.commercial_revenue.db_models import NovaCommercialFollowUp, NovaCommercialOpportunity
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.db_models import (
    NovaMoneyMakerOffer,
    NovaMoneyMakerOrder,
    NovaMoneyMakerPayment,
    NovaMoneyMakerProspect,
)
from app.core.nova.moneymaker.discovery import discover_prospects
from app.core.nova.moneymaker.payments import classify_payment_lane
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.core.nova.moneymaker.service import classify_consent


FAILURE_CLASSES = (
    "unauthorized_delivery",
    "opt_out",
    "missing_consent",
    "missing_public_source",
    "duplicate_contact",
    "placeholder_or_demo_identity",
)


def classify_contact_stage(
    prospect: NovaMoneyMakerProspect,
    *,
    paying: bool = False,
    negotiating: bool = False,
) -> str:
    if paying:
        return "paying_customer"
    kind = classify_consent(prospect)
    if negotiating or str(prospect.status or "") in {"offer_prepared", "checkout_open"}:
        return "active_negotiation"
    if kind == "genuine":
        return "consented_contact"
    return "prospective_customer"


def _paying_prospect_ids(db: Session, organization_id: str) -> set[str]:
    payments = (
        db.query(NovaMoneyMakerPayment)
        .filter(
            NovaMoneyMakerPayment.organization_id == organization_id,
            NovaMoneyMakerPayment.status == "verified",
        )
        .all()
    )
    actual_order_ids = {
        payment.order_id
        for payment in payments
        if classify_payment_lane(payment.payment_mode) == "ACTUAL"
    }
    if not actual_order_ids:
        return set()
    orders = (
        db.query(NovaMoneyMakerOrder)
        .filter(
            NovaMoneyMakerOrder.organization_id == organization_id,
            NovaMoneyMakerOrder.id.in_(actual_order_ids),
        )
        .all()
    )
    return {order.prospect_id for order in orders}


def _prepared_proposals(db: Session, organization_id: str, contacts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    offers = {row["offer_id"]: row for row in customer_offers()}
    inspection = offers.get("moneymaker_website_inspection") or next(iter(offers.values()))
    stored_offers = (
        db.query(NovaMoneyMakerOffer)
        .filter(NovaMoneyMakerOffer.organization_id == organization_id)
        .all()
    )
    by_prospect = {row.prospect_id: row for row in stored_offers}
    drafts = []
    for contact in contacts:
        if contact["stage"] == "paying_customer":
            continue
        stored = by_prospect.get(contact["prospect_id"])
        drafts.append(
            {
                "prospect_id": contact["prospect_id"],
                "company": contact["company"],
                "offer_id": inspection["offer_id"],
                "price_cents": int(stored.price_cents) if stored is not None else int(inspection["price_cents"]),
                "personalized_for": contact["company"],
                "draft": (
                    f"Prepared owner-reviewed proposal for {contact['company']}: "
                    f"{inspection['name']} at the disclosed catalog price. Delivery stays owner-gated."
                ),
                "owner_approved": bool(stored.owner_approved) if stored is not None else False,
                "sent": False,
                "automatic_outreach": False,
            }
        )
    return drafts


def acquisition_snapshot(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_moneymaker_schema(db.get_bind())
    ensure_nova_commercial_revenue_schema(db.get_bind())
    discovery = discover_prospects(locality="global")
    rows = (
        db.query(NovaMoneyMakerProspect)
        .filter(NovaMoneyMakerProspect.organization_id == organization_id)
        .all()
    )
    paying_ids = _paying_prospect_ids(db, organization_id)
    offer_rows = (
        db.query(NovaMoneyMakerOffer)
        .filter(NovaMoneyMakerOffer.organization_id == organization_id)
        .all()
    )
    negotiating_ids = {row.prospect_id for row in offer_rows}
    contacts = []
    seen_email: set[str] = set()
    seen_growth: set[str] = set()
    duplicates = 0
    for row in rows:
        email_key = f"{row.organization_id}:{str(row.email or '').strip().lower()}"
        growth_key = f"{row.organization_id}:{row.growth_prospect_id}"
        duplicate = email_key in seen_email or growth_key in seen_growth
        if duplicate:
            duplicates += 1
        seen_email.add(email_key)
        seen_growth.add(growth_key)
        source_verified = str(row.public_source_url or "").startswith("https://")
        paying = row.id in paying_ids
        contacts.append(
            {
                "prospect_id": row.id,
                "growth_prospect_id": row.growth_prospect_id,
                "company": row.company,
                "email_present": bool(row.email),
                "source_url": row.public_source_url,
                "source_verified": source_verified,
                "stage": classify_contact_stage(
                    row,
                    paying=paying,
                    negotiating=row.id in negotiating_ids or str(row.status or "") in {"offer_prepared", "checkout_open"},
                ),
                "consent_kind": classify_consent(row),
                "communication_preference": "owner_reviewed_only",
                "opt_out": False,
                "duplicate": duplicate,
                "outreach_sent": False,
                "segment": "paying_customer" if paying else "private_sector_first_customer",
            }
        )
    stages = {
        "prospective_customer": sum(1 for row in contacts if row["stage"] == "prospective_customer"),
        "consented_contact": sum(1 for row in contacts if row["stage"] == "consented_contact"),
        "active_negotiation": sum(1 for row in contacts if row["stage"] == "active_negotiation"),
        "paying_customer": sum(1 for row in contacts if row["stage"] == "paying_customer"),
    }
    follow_ups = (
        db.query(NovaCommercialFollowUp)
        .filter(
            NovaCommercialFollowUp.organization_id == organization_id,
            NovaCommercialFollowUp.status == "open",
        )
        .all()
    )
    pipeline_rows = (
        db.query(NovaCommercialOpportunity)
        .filter(NovaCommercialOpportunity.organization_id == organization_id)
        .all()
    )
    converted = sum(1 for row in pipeline_rows if row.stage in {"payment", "fulfillment", "approved_reference"} and row.payment_lane == "ACTUAL")
    return {
        "organization_id": organization_id,
        "fabricated": False,
        "automatic_outreach_authorized": False,
        "communications_prepared_for_authorized_delivery": True,
        "discovered_count": discovery.get("discovered_count", 0),
        "growth_catalog_source": discovery.get("source"),
        "stored_contacts": contacts,
        "duplicate_contacts": duplicates,
        "stages": stages,
        "segments": {
            "private_sector_first_customer": sum(1 for row in contacts if row["segment"] == "private_sector_first_customer"),
            "paying_customer": stages["paying_customer"],
        },
        "prepared_proposals": _prepared_proposals(db, organization_id, contacts),
        "follow_up_queue": [
            {
                "id": row.id,
                "opportunity_id": row.opportunity_id,
                "status": row.status,
                "channel": row.channel,
                "note": row.note,
                "due_at": row.due_at,
                "sent": bool(row.sent),
            }
            for row in follow_ups
        ],
        "appointment_scheduling": {
            "integration": "owner_follow_up_tasks",
            "live_calendar_actions": False,
            "open_owner_tasks": len(follow_ups),
        },
        "delivery_failure_classes": list(FAILURE_CLASSES),
        "opt_out_enforced": True,
        "lead_conversion": {
            "pipeline_count": len(pipeline_rows),
            "actual_converted_count": converted,
            "paying_customers": stages["paying_customer"],
            "simulated_or_test_excluded": True,
        },
        "paying_customers_require_actual_settlement": True,
    }


def refuse_delivery_without_authorization(
    *,
    opted_out: bool = False,
    consent_kind: str = "none",
    source_verified: bool = True,
    duplicate: bool = False,
) -> dict[str, Any]:
    if opted_out:
        failure = "opt_out"
    elif duplicate:
        failure = "duplicate_contact"
    elif not source_verified:
        failure = "missing_public_source"
    elif str(consent_kind or "none") != "genuine":
        failure = "missing_consent"
    else:
        failure = "unauthorized_delivery"
    return {
        "sent": False,
        "automatic_outreach_authorized": False,
        "opt_out": bool(opted_out),
        "failure_class": failure,
    }
