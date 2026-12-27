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
    NovaCommercialExpense,
    NovaCommercialLifecycleTask,
    NovaCommercialPastPerformance,
)
from app.core.nova.commercial_revenue.deliverables import DeliverableError, build_deliverable
from app.core.nova.commercial_revenue.past_performance import (
    PastPerformanceError,
    record_verified_past_performance,
)
from app.core.nova.commercial_revenue.revenue_ledger import revenue_lanes
from app.core.nova.commercial_revenue.schema_ensure import ensure_nova_commercial_revenue_schema
from app.core.nova.moneymaker.db_models import (
    NovaMoneyMakerOrder,
    NovaMoneyMakerPayment,
    NovaMoneyMakerWebhookEvent,
)
from app.core.nova.moneymaker.payments import (
    classify_payment_lane,
    live_authorized,
    live_charges_enabled,
    payment_mode,
    stripe_signature_header,
    verify_webhook_signature,
    webhook_secret,
)
from app.core.nova.moneymaker.reporting import get_ops_report, store_ops_report
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema
from app.core.nova.moneymaker.service import MoneyMakerError, MoneyMakerService, classify_consent

LIFECYCLE_KINDS = ("retention", "referral", "revision", "renewal")
ACCEPTANCE_REQUIRED_KINDS = {"retention", "referral", "renewal"}
DELIVERABLE_BUILDERS = {
    "website_assessment": "website_assessment",
    "proposed_website_assessment_29": "website_assessment",
    "moneymaker_website_inspection": "website_assessment",
    "proposed_spreadsheet_services_49": "spreadsheet_reconciliation",
    "proposed_workflow_assessment_99": "workflow_assessment",
    "research": "research",
}
MAX_RECOVERY_ATTEMPTS = 3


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
    blockers: list[str] = []
    if not secret_configured:
        blockers.append("STRIPE_MONEYMAKER_WEBHOOK_SECRET is not configured")
    if mode == "LIVE_BLOCKED":
        blockers.append("LIVE Stripe key is present and LIVE charges are not authorized")
    return {
        "payment_mode": mode,
        "test_mode": mode == "TEST",
        "simulated_mode": mode == "SIMULATED",
        "webhook_path": "/api/nova/moneymaker/webhook",
        "commercial_webhook_ingest_path": "/api/nova/commercial-revenue/webhooks/ingest",
        "webhook_secret_configured": secret_configured,
        "webhook_secret_returned": False,
        "signature_verification_required": True,
        "signature": signature,
        "handled_event_types": [
            "checkout.session.completed",
            "checkout.session.async_payment_succeeded",
            "charge.refunded",
        ],
        "consent_kinds": ["genuine", "simulated", "legacy_unverified", "none"],
        "genuine_consent_required_for_live_checkout": True,
        "simulated_consent_cannot_authorize_live": True,
        "live_charges_enabled": bool(live_charges_enabled()),
        "live_webhook_blocked_without_authorization": True,
        "duplicate_event_prevention": True,
        "refunds_idempotent": True,
        "ready_for_owner_test_webhook": secret_configured and mode in {"TEST", "SIMULATED", "LIVE_BLOCKED"},
        "blockers": blockers,
        "blocker": blockers[0] if blockers else None,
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


def ingest_signed_webhook(db: Session, payload: bytes, signature: str) -> dict[str, Any]:
    verified = verify_webhook_signature(payload, signature)
    if not verified.get("ok"):
        raise Batch2Error(
            str(verified.get("error") or "invalid_signature"),
            code=str(verified.get("error") or "invalid_signature"),
            http_status=400,
        )
    event = verified["event"]
    if bool(event.get("livemode")) and not live_authorized():
        raise Batch2Error("LIVE Stripe webhooks stay blocked.", code="live_stripe_blocked", http_status=403)
    try:
        result = MoneyMakerService(db).process_webhook_event(event)
    except MoneyMakerError as exc:
        raise Batch2Error(exc.args[0] if exc.args else "webhook_failed", code=exc.code, http_status=exc.http_status) from exc
    result["signature_verified"] = True
    result["live_charge"] = False
    result["webhook_secret_returned"] = False
    return result


def reconcile_payments(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_moneymaker_schema(db.get_bind())
    orders = db.query(NovaMoneyMakerOrder).filter(NovaMoneyMakerOrder.organization_id == organization_id).all()
    payments = db.query(NovaMoneyMakerPayment).filter(NovaMoneyMakerPayment.organization_id == organization_id).all()
    order_ids = {row.id for row in orders}
    session_ids = {row.stripe_checkout_session_id for row in orders if row.stripe_checkout_session_id}
    events = db.query(NovaMoneyMakerWebhookEvent).all()
    org_events = []
    for event in events:
        result = json.loads(event.result_json or "{}")
        if not isinstance(result, dict):
            continue
        if result.get("order_id") in order_ids or result.get("session_id") in session_ids:
            org_events.append(event)
        elif result.get("organization_id") == organization_id:
            org_events.append(event)
    paid_orders = [row for row in orders if row.payment_status == "paid"]
    payment_orders = {row.order_id for row in payments if row.status == "verified"}
    unmatched_paid = [row.id for row in paid_orders if row.id not in payment_orders]
    refunded_orders = [row.id for row in orders if row.payment_status == "refunded"]
    refunded_payments = {row.order_id for row in payments if row.status == "refunded"}
    unmatched_refunds = [order_id for order_id in refunded_orders if order_id not in refunded_payments]
    intents = [row.stripe_payment_intent_id for row in payments]
    duplicate_intents = len(intents) - len(set(intents))
    return {
        "organization_id": organization_id,
        "order_count": len(orders),
        "payment_count": len(payments),
        "webhook_event_count": len(org_events),
        "paid_without_verified_payment": unmatched_paid,
        "refunded_without_refund_record": unmatched_refunds,
        "duplicate_payment_intents": max(duplicate_intents, 0),
        "reconciled": not unmatched_paid and not unmatched_refunds and duplicate_intents <= 0,
        "live_charges_enabled": bool(live_charges_enabled()),
    }


def validate_deliverable(deliverable: dict[str, Any]) -> dict[str, Any]:
    kind = str(deliverable.get("kind") or "")
    failures: list[str] = []
    if kind == "website_assessment":
        if not str(deliverable.get("url") or "").startswith("https://"):
            failures.append("missing_https_url")
        if deliverable.get("fabricated_rankings"):
            failures.append("fabricated_rankings")
        if "findings" not in deliverable:
            failures.append("missing_findings")
        if not list(deliverable.get("recommended_next_steps") or []) and list(deliverable.get("findings") or []):
            failures.append("missing_next_steps")
    elif kind == "spreadsheet_reconciliation":
        if int(deliverable.get("row_count") or 0) < 1:
            failures.append("empty_spreadsheet")
        if "duplicate_keys" not in deliverable or "missing_values" not in deliverable:
            failures.append("missing_reconciliation_lists")
        if not list(deliverable.get("change_log") or []):
            failures.append("missing_change_log")
        cleaned_rows = deliverable.get("cleaned_rows")
        if not isinstance(cleaned_rows, list):
            failures.append("missing_cleaned_rows")
        elif int(deliverable.get("cleaned_row_count") or 0) != len(cleaned_rows):
            failures.append("cleaned_row_count_mismatch")
        if not str(deliverable.get("cleaned_csv") or "").strip():
            failures.append("missing_cleaned_csv")
    elif kind == "workflow_assessment":
        if not deliverable.get("steps"):
            failures.append("missing_steps")
        if not deliverable.get("workflow_map"):
            failures.append("missing_workflow_map")
        if deliverable.get("implementation_included"):
            failures.append("implementation_must_be_quoted_separately")
    elif kind == "research":
        if not deliverable.get("sources"):
            failures.append("missing_sources")
        if not deliverable.get("findings"):
            failures.append("missing_findings")
        if deliverable.get("fabricated"):
            failures.append("fabricated_research")
    else:
        failures.append("unsupported_deliverable")
    return {"passed": not failures, "failures": failures, "checked_at": _now()}


def _verified_payment(db: Session, organization_id: str, order_id: str) -> NovaMoneyMakerPayment | None:
    return (
        db.query(NovaMoneyMakerPayment)
        .filter(
            NovaMoneyMakerPayment.organization_id == organization_id,
            NovaMoneyMakerPayment.order_id == order_id,
            NovaMoneyMakerPayment.status == "verified",
        )
        .one_or_none()
    )


def _assign_operations(organization_id: str, order_id: str, deliverable: dict[str, Any], quality: dict[str, Any]) -> dict[str, Any]:
    existing = get_ops_report(organization_id) or {}
    report = dict(existing.get("report") or {}) if isinstance(existing, dict) else {}
    fulfillments = list(report.get("commercial_fulfillments") or [])
    fulfillments = [row for row in fulfillments if row.get("order_id") != order_id]
    fulfillments.append(
        {
            "order_id": order_id,
            "assigned_agent": "operations",
            "deliverable_kind": deliverable.get("kind"),
            "quality_passed": bool(quality.get("passed")),
            "updated_at": _now(),
        }
    )
    report["commercial_fulfillments"] = fulfillments[-40:]
    report["operations_agent_linked"] = True
    report["automatic_outreach"] = False
    stored = store_ops_report(organization_id, report)
    return {
        "assigned_agent": "operations",
        "operations_report_received_at": stored.get("received_at"),
        "durable": True,
    }


def _persist_recovery(db: Session, existing: NovaCommercialDelivery | None, organization_id: str, order_id: str, offer_id: str) -> None:
    now = _now()
    if existing is None:
        existing = NovaCommercialDelivery(
            id=_id("cdl"),
            organization_id=organization_id,
            order_id=order_id,
            offer_id=offer_id,
            status="recovery_required",
            assigned_agent="operations",
            quality_json="{}",
            deliverable_json="{}",
            recovery_count=1,
            customer_accepted=False,
            created_at=now,
            updated_at=now,
        )
        db.add(existing)
    elif existing.status == "delivered":
        # A failed rebuild must not revoke a completed delivery or its acceptance.
        existing.recovery_count = int(existing.recovery_count or 0) + 1
        existing.updated_at = now
    else:
        existing.recovery_count = int(existing.recovery_count or 0) + 1
        existing.status = "recovery_required"
        existing.updated_at = now
    db.commit()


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
    if order.payment_status == "refunded":
        raise Batch2Error("Refunded orders cannot be fulfilled.", code="refunded")
    if order.payment_status != "paid":
        raise Batch2Error("Fulfillment requires a verified payment.", code="unpaid")
    payment = _verified_payment(db, organization_id, order_id)
    if payment is None:
        raise Batch2Error("Fulfillment requires a verified payment record.", code="payment_unverified")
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
    retrying = existing is not None and (recover or existing.status != "delivered")
    if retrying and existing is not None and int(existing.recovery_count or 0) >= MAX_RECOVERY_ATTEMPTS:
        raise Batch2Error("Recovery retry limit reached.", code="recovery_limit")
    kind = DELIVERABLE_BUILDERS.get(offer_id, "research" if offer_id == "research" else "")
    if not kind:
        raise Batch2Error("Offer has no Operations deliverable.", code="unsupported_offer")
    try:
        deliverable = build_deliverable(kind, inputs)
        quality = validate_deliverable(deliverable)
    except DeliverableError as exc:
        _persist_recovery(db, existing, organization_id, order_id, offer_id)
        raise Batch2Error(exc.message, code=exc.code) from exc
    if not quality["passed"]:
        _persist_recovery(db, existing, organization_id, order_id, offer_id)
        raise Batch2Error("Deliverable failed quality validation.", code="quality_failed")
    assignment = _assign_operations(organization_id, order_id, deliverable, quality)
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
            recovery_count=1 if retrying else 0,
            customer_accepted=False,
            created_at=now,
            updated_at=now,
        )
        db.add(existing)
    else:
        existing.status = "delivered"
        existing.offer_id = offer_id
        existing.assigned_agent = "operations"
        existing.quality_json = json.dumps(quality)
        existing.deliverable_json = json.dumps(deliverable)
        existing.recovery_count = int(existing.recovery_count or 0) + (1 if retrying else 0)
        existing.customer_accepted = False
        existing.updated_at = now
    db.commit()
    payload = _delivery_dict(existing)
    payload["duplicate"] = False
    payload["live_charge"] = False
    payload["operations_assignment"] = assignment
    payload["payment_lane"] = classify_payment_lane(payment.payment_mode)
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
    quality = json.loads(row.quality_json or "{}")
    if not quality.get("passed"):
        raise Batch2Error("Customer acceptance requires a quality-passed delivery.", code="quality_failed")
    if not accepted:
        raise Batch2Error("Customer acceptance must be explicit.", code="acceptance_required")
    if row.customer_accepted:
        payload = _delivery_dict(row)
        payload["duplicate"] = True
        return payload
    row.customer_accepted = True
    row.updated_at = _now()
    db.commit()
    payload = _delivery_dict(row)
    payload["duplicate"] = False
    return payload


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
    delivery = (
        db.query(NovaCommercialDelivery)
        .filter(
            NovaCommercialDelivery.organization_id == organization_id,
            NovaCommercialDelivery.order_id == order_id,
        )
        .one_or_none()
    )
    if delivery is None or delivery.status != "delivered":
        raise Batch2Error("Lifecycle work requires a delivered order.", code="not_delivered")
    if cleaned in ACCEPTANCE_REQUIRED_KINDS and not delivery.customer_accepted:
        raise Batch2Error("Retention, referral, and renewal require customer acceptance.", code="acceptance_required")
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
    default_notes = {
        "retention": "Owner review required before any retention follow-up. No automatic outreach.",
        "referral": "Owner review required before any referral request. No automatic outreach.",
        "revision": "Owner-scoped revision recorded. Delivery recovery may be requested separately.",
        "renewal": "Owner review required before any renewal offer. No automatic outreach.",
    }
    row = NovaCommercialLifecycleTask(
        id=_id("clc"),
        organization_id=organization_id,
        order_id=order_id,
        kind=cleaned,
        status="owner_review",
        sent=False,
        note=str(note or default_notes[cleaned])[:500],
        created_at=_now(),
    )
    db.add(row)
    db.commit()
    return _lifecycle_dict(row, duplicate=False)


def record_expense(
    db: Session,
    organization_id: str,
    *,
    amount_cents: int,
    category: str,
    evidence_ref: str,
    note: str = "",
) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    amount = int(amount_cents)
    evidence = str(evidence_ref or "").strip()
    if amount <= 0:
        raise Batch2Error("Expense amount must be a positive cent value.", code="expense_amount_invalid")
    if len(evidence) < 4:
        raise Batch2Error("An expense evidence reference is required.", code="evidence_required")
    existing = (
        db.query(NovaCommercialExpense)
        .filter(
            NovaCommercialExpense.organization_id == organization_id,
            NovaCommercialExpense.evidence_ref == evidence,
        )
        .one_or_none()
    )
    if existing is not None:
        payload = _expense_dict(existing)
        payload["duplicate"] = True
        return payload
    row = NovaCommercialExpense(
        id=_id("cexp"),
        organization_id=organization_id,
        amount_cents=amount,
        category=str(category or "operations")[:80],
        evidence_ref=evidence[:240],
        note=str(note or "")[:500],
        recorded_at=_now(),
    )
    db.add(row)
    db.commit()
    payload = _expense_dict(row)
    payload["duplicate"] = False
    return payload


def admit_past_performance(
    db: Session,
    organization_id: str,
    order_id: str,
    *,
    customer_name: str,
    title: str,
    evidence_ref: str,
    verified_by: str,
    owner_verified: bool,
) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    ensure_nova_moneymaker_schema(db.get_bind())
    delivery = (
        db.query(NovaCommercialDelivery)
        .filter(
            NovaCommercialDelivery.organization_id == organization_id,
            NovaCommercialDelivery.order_id == order_id,
        )
        .one_or_none()
    )
    if delivery is None or not delivery.customer_accepted:
        raise Batch2Error("Past performance requires customer-accepted delivery.", code="acceptance_required")
    payment = (
        db.query(NovaMoneyMakerPayment)
        .filter(
            NovaMoneyMakerPayment.organization_id == organization_id,
            NovaMoneyMakerPayment.order_id == order_id,
        )
        .one_or_none()
    )
    if payment is None or classify_payment_lane(payment.payment_mode) != "ACTUAL" or payment.status != "verified":
        raise Batch2Error(
            "Simulated and TEST work cannot enter the genuine past-performance vault.",
            code="non_actual_lane_rejected",
        )
    try:
        record = record_verified_past_performance(
            db,
            organization_id,
            customer_name=customer_name,
            title=title,
            evidence_ref=evidence_ref,
            source_lane="ACTUAL",
            verified_by=verified_by,
            owner_verified=owner_verified,
        )
    except PastPerformanceError as exc:
        raise Batch2Error(exc.message, code=exc.code, http_status=exc.http_status) from exc
    record["order_id"] = order_id
    record["vault"] = True
    record["public_claim"] = False
    return record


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
        "genuine_only": True,
    }


def financial_report(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    lanes = revenue_lanes(db, organization_id)
    recorded = (
        db.query(NovaCommercialExpense)
        .filter(NovaCommercialExpense.organization_id == organization_id)
        .all()
    )
    commercial_expenses_cents = sum(int(row.amount_cents or 0) for row in recorded)
    work_expenses_cents = 0
    work_expense_count = 0
    try:
        from app.core.nova.work_revenue.models import NovaWorkOpportunity

        rows = (
            db.query(NovaWorkOpportunity)
            .filter(NovaWorkOpportunity.organization_id == organization_id)
            .all()
        )
        work_recorded = [row for row in rows if row.expenses]
        work_expense_count = len(work_recorded)
        work_expenses_cents = sum(int(round(float(row.expenses or 0) * 100)) for row in work_recorded)
    except Exception:
        work_expenses_cents = 0
        work_expense_count = 0
    expenses_cents = commercial_expenses_cents + work_expenses_cents
    if commercial_expenses_cents and work_expenses_cents:
        expense_source = "commercial_and_work_revenue_owner_recorded_expenses"
    elif commercial_expenses_cents:
        expense_source = "owner_recorded_commercial_expenses"
    elif work_expenses_cents:
        expense_source = "work_revenue_owner_recorded_expenses"
    else:
        expense_source = "no_verified_expense_records"
    actual = int(lanes.get("actual_revenue_cents") or 0)
    refunded = int(lanes.get("actual_refunded_cents") or 0)
    # actual_revenue_cents already excludes refunded settlements.
    net = actual - expenses_cents
    return {
        "organization_id": organization_id,
        "fabricated": False,
        "actual_revenue_cents": actual,
        "actual_refunded_cents": refunded,
        "refunds_excluded_from_actual_revenue": True,
        "expenses_cents": expenses_cents,
        "commercial_expenses_cents": commercial_expenses_cents,
        "work_revenue_expenses_cents": work_expenses_cents,
        "expense_source": expense_source,
        "expense_count": len(recorded) + work_expense_count,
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


def _expense_dict(row: NovaCommercialExpense) -> dict[str, Any]:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "amount_cents": int(row.amount_cents or 0),
        "category": row.category,
        "evidence_ref": row.evidence_ref,
        "note": row.note,
        "recorded_at": row.recorded_at,
    }
