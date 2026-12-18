"""Commercial Batch 2: TEST payment readiness, fulfillment, and finance.

LIVE charges, outreach, and public past-performance claims stay off.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.commercial_revenue.db_models import (
    NovaCommercialDelivery,
    NovaCommercialLifecycleTask,
    NovaCommercialPastPerformance,
)
from app.core.nova.commercial_revenue.revenue_ledger import revenue_lanes
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.db_models import (
    NovaMoneyMakerOrder,
    NovaMoneyMakerPayment,
    NovaMoneyMakerWebhookEvent,
)
from app.core.nova.moneymaker.payments import (
    live_charges_enabled,
    payment_mode,
    stripe_signature_header,
    verify_webhook_signature,
    webhook_secret,
)
from app.core.nova.moneymaker.service import classify_consent
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema

LIFECYCLE_KINDS = ("retention", "referral", "revision", "renewal")
DELIVERABLE_BUILDERS = {
    "website_assessment": "website_assessment",
    "proposed_website_assessment_29": "website_assessment",
    "moneymaker_website_inspection": "website_assessment",
    "proposed_spreadsheet_services_49": "spreadsheet_reconciliation",
    "proposed_workflow_assessment_99": "workflow_assessment",
    "research": "research",
}


class Batch2Error(Exception):
    def __init__(self, message: str, *, code: str, http_status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def payment_readiness() -> dict[str, Any]:
    secret = webhook_secret()
    secret_configured = bool(secret)
    mode = payment_mode()
    signature = {
        "checked": False,
        "valid_signature_accepted": False,
        "invalid_signature_rejected": False,
        "secret_returned": False,
    }
    if secret_configured:
        payload = b'{"id":"evt_commercial_readiness","object":"event","type":"checkout.session.completed"}'
        header = stripe_signature_header(payload, secret)
        accepted = verify_webhook_signature(payload, header)
        rejected = verify_webhook_signature(payload, "t=1,v1=deadbeef")
        signature = {
            "checked": True,
            "valid_signature_accepted": bool(accepted.get("ok")),
            "invalid_signature_rejected": rejected.get("ok") is False,
            "secret_returned": False,
        }
    return {
        "payment_mode": mode,
        "test_mode": mode == "TEST",
        "webhook_path": "/api/nova/moneymaker/webhook",
        "webhook_secret_configured": secret_configured,
        "webhook_secret_returned": False,
        "signature_verification_required": True,
        "signature": signature,
        "consent_kinds": ["genuine", "simulated", "legacy_unverified", "none"],
        "genuine_consent_required_for_live_checkout": True,
        "simulated_consent_cannot_authorize_live": True,
        "live_charges_enabled": bool(live_charges_enabled()),
        "live_webhook_blocked_without_authorization": True,
        "duplicate_event_prevention": True,
        "refunds_idempotent": True,
        "ready_for_owner_test_webhook": secret_configured and mode in {"TEST", "SIMULATED", "LIVE_BLOCKED"},
        "blocker": None if secret_configured else "STRIPE_MONEYMAKER_WEBHOOK_SECRET is not configured",
    }


def consent_gate(prospect: Any) -> dict[str, Any]:
    kind = classify_consent(prospect)
    return {
        "consent_kind": kind,
        "genuine_customer_record": kind == "genuine",
        "simulated_consent": kind == "simulated",
        "legacy_consent": kind == "legacy_unverified",
        "live_checkout_allowed": kind == "genuine" and bool(live_charges_enabled()),
        "automatic_outreach": False,
    }


def reconcile_payments(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_moneymaker_schema(db.get_bind())
    orders = db.query(NovaMoneyMakerOrder).filter(NovaMoneyMakerOrder.organization_id == organization_id).all()
    payments = db.query(NovaMoneyMakerPayment).filter(NovaMoneyMakerPayment.organization_id == organization_id).all()
    events = db.query(NovaMoneyMakerWebhookEvent).all()
    paid_orders = [row for row in orders if row.payment_status == "paid"]
    payment_orders = {row.order_id for row in payments if row.status == "verified"}
    unmatched_paid = [row.id for row in paid_orders if row.id not in payment_orders]
    duplicate_intents = len(payments) - len({row.stripe_payment_intent_id for row in payments})
    return {
        "organization_id": organization_id,
        "order_count": len(orders),
        "payment_count": len(payments),
        "webhook_event_count": len(events),
        "paid_without_verified_payment": unmatched_paid,
        "duplicate_payment_intents": max(duplicate_intents, 0),
        "reconciled": not unmatched_paid and duplicate_intents <= 0,
        "live_charges_enabled": bool(live_charges_enabled()),
    }


def _build_deliverable(kind: str, inputs: dict[str, Any]) -> dict[str, Any]:
    if kind == "website_assessment":
        url = str(inputs.get("url") or "").strip()
        findings = list(inputs.get("findings") or [])
        if not url.startswith("https://"):
            raise Batch2Error("Website assessment requires an https URL.", code="url_required")
        return {"kind": kind, "url": url, "findings": findings, "summary": f"{len(findings)} observed findings"}
    if kind == "spreadsheet_reconciliation":
        rows = list(inputs.get("rows") or [])
        return {
            "kind": kind,
            "row_count": len(rows),
            "duplicate_keys": list(inputs.get("duplicate_keys") or []),
            "missing_values": list(inputs.get("missing_values") or []),
        }
    if kind == "workflow_assessment":
        steps = list(inputs.get("steps") or [])
        if not steps:
            raise Batch2Error("Workflow assessment requires process steps.", code="steps_required")
        return {"kind": kind, "steps": steps, "gaps": list(inputs.get("gaps") or [])}
    sources = list(inputs.get("sources") or [])
    if not sources:
        raise Batch2Error("Research deliverable requires cited sources.", code="sources_required")
    return {"kind": "research", "sources": sources, "findings": list(inputs.get("findings") or [])}


def validate_deliverable(deliverable: dict[str, Any]) -> dict[str, Any]:
    kind = str(deliverable.get("kind") or "")
    failures: list[str] = []
    if kind == "website_assessment" and not str(deliverable.get("url") or "").startswith("https://"):
        failures.append("missing_https_url")
    if kind == "spreadsheet_reconciliation" and "row_count" not in deliverable:
        failures.append("missing_row_count")
    if kind == "workflow_assessment" and not deliverable.get("steps"):
        failures.append("missing_steps")
    if kind == "research" and not deliverable.get("sources"):
        failures.append("missing_sources")
    if kind == "website_assessment" and not list(deliverable.get("findings") or []):
        failures.append("missing_findings")
    if kind == "spreadsheet_reconciliation" and int(deliverable.get("row_count") or 0) < 1:
        failures.append("empty_spreadsheet")
    if kind not in {"website_assessment", "spreadsheet_reconciliation", "workflow_assessment", "research"}:
        failures.append("unsupported_deliverable")
    return {"passed": not failures, "failures": failures, "checked_at": _now()}


def fulfill_paid_order(
    db: Session,
    organization_id: str,
    order_id: str,
    *,
    offer_id: str,
    inputs: dict[str, Any],
    recover: bool = False,
) -> dict[str, Any]:
    ensure_nova_moneymaker_schema(db.get_bind())
    ensure_nova_commercial_revenue_schema(db.get_bind())
    order = (
        db.query(NovaMoneyMakerOrder)
        .filter(NovaMoneyMakerOrder.organization_id == organization_id, NovaMoneyMakerOrder.id == order_id)
        .one_or_none()
    )
    if order is None:
        raise Batch2Error("Order not found.", code="order_not_found", http_status=404)
    if order.payment_status != "paid":
        raise Batch2Error("Fulfillment requires a verified payment.", code="unpaid")
    existing = (
        db.query(NovaCommercialDelivery)
        .filter(
            NovaCommercialDelivery.organization_id == organization_id,
            NovaCommercialDelivery.order_id == order_id,
        )
        .one_or_none()
    )
    if existing is not None and existing.status == "delivered" and not recover:
        payload = _delivery_dict(existing)
        payload["duplicate"] = True
        return payload
    kind = DELIVERABLE_BUILDERS.get(offer_id, "research" if offer_id == "research" else "")
    if not kind:
        raise Batch2Error("Offer has no Operations deliverable.", code="unsupported_offer")
    try:
        deliverable = _build_deliverable(kind, inputs)
        quality = validate_deliverable(deliverable)
    except Batch2Error:
        if existing is None:
            raise
        existing.recovery_count = int(existing.recovery_count or 0) + 1
        existing.status = "recovery_required"
        existing.updated_at = _now()
        db.commit()
        raise
    if not quality["passed"]:
        raise Batch2Error("Deliverable failed quality validation.", code="quality_failed")
    now = _now()
    if existing is None:
        existing = NovaCommercialDelivery(
            id=_id("cdl"),
            organization_id=organization_id,
            order_id=order_id,
            offer_id=offer_id,
            status="delivered",
            assigned_agent="operations",
            quality_json=json.dumps(quality),
            deliverable_json=json.dumps(deliverable),
            recovery_count=1 if recover else 0,
            customer_accepted=False,
            created_at=now,
            updated_at=now,
        )
        db.add(existing)
    else:
        existing.status = "delivered"
        existing.quality_json = json.dumps(quality)
        existing.deliverable_json = json.dumps(deliverable)
        existing.recovery_count = int(existing.recovery_count or 0) + (1 if recover else 0)
        existing.updated_at = now
    db.commit()
    payload = _delivery_dict(existing)
    payload["duplicate"] = False
    payload["live_charge"] = False
    return payload


def accept_delivery(db: Session, organization_id: str, order_id: str, *, accepted: bool) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    row = (
        db.query(NovaCommercialDelivery)
        .filter(
            NovaCommercialDelivery.organization_id == organization_id,
            NovaCommercialDelivery.order_id == order_id,
        )
        .one_or_none()
    )
    if row is None or row.status != "delivered":
        raise Batch2Error("Customer acceptance requires a delivered order.", code="not_delivered")
    if not accepted:
        raise Batch2Error("Customer acceptance must be explicit.", code="acceptance_required")
    row.customer_accepted = True
    row.updated_at = _now()
    db.commit()
    return _delivery_dict(row)


def queue_lifecycle_task(
    db: Session,
    organization_id: str,
    order_id: str,
    *,
    kind: str,
    note: str = "",
) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    cleaned = str(kind or "").strip().lower()
    if cleaned not in LIFECYCLE_KINDS:
        raise Batch2Error("Lifecycle kind must be retention, referral, revision, or renewal.", code="lifecycle_kind_invalid")
    existing = (
        db.query(NovaCommercialLifecycleTask)
        .filter(
            NovaCommercialLifecycleTask.organization_id == organization_id,
            NovaCommercialLifecycleTask.order_id == order_id,
            NovaCommercialLifecycleTask.kind == cleaned,
        )
        .one_or_none()
    )
    if existing is not None:
        return _lifecycle_dict(existing, duplicate=True)
    row = NovaCommercialLifecycleTask(
        id=_id("clc"),
        organization_id=organization_id,
        order_id=order_id,
        kind=cleaned,
        status="owner_review",
        sent=False,
        note=str(note or "Owner review required. No automatic outreach.")[:500],
        created_at=_now(),
    )
    db.add(row)
    db.commit()
    return _lifecycle_dict(row, duplicate=False)


def past_performance_vault(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    rows = (
        db.query(NovaCommercialPastPerformance)
        .filter(NovaCommercialPastPerformance.organization_id == organization_id)
        .all()
    )
    genuine = [
        row
        for row in rows
        if row.source_lane == "ACTUAL" and row.verification_status == "verified" and not row.public_claim
    ]
    return {
        "organization_id": organization_id,
        "count": len(genuine),
        "records": [
            {
                "id": row.id,
                "customer_name": row.customer_name,
                "title": row.title,
                "evidence_ref": row.evidence_ref,
                "source_lane": row.source_lane,
                "public_claim": False,
            }
            for row in genuine
        ],
        "simulated_or_test_excluded": True,
        "public_claims": False,
    }


def financial_report(db: Session, organization_id: str) -> dict[str, Any]:
    lanes = revenue_lanes(db, organization_id)
    expenses_cents = 0
    expense_source = "no_verified_expense_records"
    try:
        from app.core.nova.work_revenue.models import NovaWorkOpportunity

        rows = (
            db.query(NovaWorkOpportunity)
            .filter(NovaWorkOpportunity.organization_id == organization_id)
            .all()
        )
        recorded = [row for row in rows if row.expenses]
        if recorded:
            expenses_cents = sum(int(round(float(row.expenses or 0) * 100)) for row in recorded)
            expense_source = "work_revenue_owner_recorded_expenses"
    except Exception:
        expenses_cents = 0
    actual = int(lanes.get("actual_revenue_cents") or 0)
    refunded = int(lanes.get("actual_refunded_cents") or 0)
    net = actual - refunded - expenses_cents
    return {
        "organization_id": organization_id,
        "fabricated": False,
        "actual_revenue_cents": actual,
        "actual_refunded_cents": refunded,
        "expenses_cents": expenses_cents,
        "expense_source": expense_source,
        "net_cents": net,
        "test_revenue_cents": lanes.get("test_revenue_cents", 0),
        "simulated_revenue_cents": lanes.get("simulated_revenue_cents", 0),
        "test_and_simulated_excluded_from_net": True,
    }


def _delivery_dict(row: NovaCommercialDelivery) -> dict[str, Any]:
    return {
        "id": row.id,
        "order_id": row.order_id,
        "offer_id": row.offer_id,
        "status": row.status,
        "assigned_agent": row.assigned_agent,
        "quality": json.loads(row.quality_json or "{}"),
        "deliverable": json.loads(row.deliverable_json or "{}"),
        "recovery_count": int(row.recovery_count or 0),
        "customer_accepted": bool(row.customer_accepted),
        "automatic_outreach": False,
    }


def _lifecycle_dict(row: NovaCommercialLifecycleTask, *, duplicate: bool) -> dict[str, Any]:
    return {
        "id": row.id,
        "order_id": row.order_id,
        "kind": row.kind,
        "status": row.status,
        "sent": False,
        "note": row.note,
        "duplicate": duplicate,
        "automatic_outreach": False,
    }
