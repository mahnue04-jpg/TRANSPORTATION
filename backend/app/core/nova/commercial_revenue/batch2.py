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
    NovaMoneyMakerOffer,
    NovaMoneyMakerOrder,
    NovaMoneyMakerPayment,
    NovaMoneyMakerProspect,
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
from app.core.nova.moneymaker.reporting import store_ops_report
from app.core.nova.moneymaker.service import MoneyMakerError, MoneyMakerService, classify_consent
from app.core.nova.moneymaker.schema_ensure import ensure_nova_moneymaker_schema

LIFECYCLE_KINDS = ("retention", "referral", "revision", "renewal")
DELIVERABLE_BUILDERS = {
    "website_assessment": "website_assessment",
    "proposed_website_assessment_29": "website_assessment",
    "moneymaker_website_inspection": "website_assessment",
    "proposed_spreadsheet_services_49": "spreadsheet_reconciliation",
    "proposed_workflow_assessment_99": "workflow_assessment",
    "research": "research",
    "offer-1": "website_assessment",
}
MAX_RECOVERY_ATTEMPTS = 3
# Aliases are valid only for the service that was actually purchased.
# A MoneyMaker offer id is accepted only after the stored offer resolves to one service.
SERVICE_KIND = {
    "website": "website_assessment",
    "spreadsheet": "spreadsheet_reconciliation",
    "workflow": "workflow_assessment",
    "research": "research",
}
OFFER_SERVICE = {
    "website_assessment": "website",
    "proposed_website_assessment_29": "website",
    "moneymaker_website_inspection": "website",
    "offer-1": "website",
    "proposed_spreadsheet_services_49": "spreadsheet",
    "proposed_workflow_assessment_99": "workflow",
    "research": "research",
}
SERVICE_ALIASES = {
    "website": {
        "website_assessment",
        "proposed_website_assessment_29",
        "moneymaker_website_inspection",
        "offer-1",
    },
    "spreadsheet": {"proposed_spreadsheet_services_49"},
    "workflow": {"proposed_workflow_assessment_99"},
    "research": {"research"},
}
DRAFT_OFFER_KEYS = ("catalog_offer_id", "service_offer_id", "purchased_offer_id", "service")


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
        "test_api_enabled": mode == "TEST",
        "test_verification_ready": mode == "TEST" and secret_configured and not live_charges_enabled(),
        "test_fulfillment_requires_purchased_offer": True,
        "customer_fulfillment_path": "fulfill_paid_order",
        "customer_fulfillment_live_charge": False,
        "live_webhook_blocked_without_authorization": True,
        "duplicate_event_prevention": True,
        "refunds_idempotent": True,
        "commercial_webhook_ingest_path": "/api/nova/commercial-revenue/webhooks/ingest",
        "ready_for_owner_test_webhook": secret_configured and mode in {"TEST", "SIMULATED", "LIVE_BLOCKED"},
        "test_verification_blockers": [
            blocker
            for blocker, blocked in (
                ("stripe_test_key_and_MONEYMAKER_STRIPE_TEST_API_required", mode != "TEST"),
                ("STRIPE_MONEYMAKER_WEBHOOK_SECRET is not configured", not secret_configured),
                ("live_charges_must_stay_off", bool(live_charges_enabled())),
            )
            if blocked
        ],
        "blocker": None if secret_configured else "STRIPE_MONEYMAKER_WEBHOOK_SECRET is not configured",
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
        raise Batch2Error(str(exc), code=exc.code, http_status=exc.http_status) from exc
    result["signature_verified"] = True
    result["live_charge"] = False
    result["webhook_secret_returned"] = False
    return result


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
    order_ids = {row.id for row in orders}
    session_ids = {row.stripe_checkout_session_id for row in orders if row.stripe_checkout_session_id}
    events = []
    for event in db.query(NovaMoneyMakerWebhookEvent).all():
        result = json.loads(event.result_json or "{}")
        if not isinstance(result, dict):
            continue
        if result.get("organization_id") == organization_id:
            events.append(event)
        elif result.get("order_id") in order_ids or result.get("session_id") in session_ids:
            events.append(event)
    paid_orders = [row for row in orders if row.payment_status == "paid"]
    payments_by_order = {row.order_id: row for row in payments if row.status == "verified"}
    unmatched_paid = []
    mismatched_payments = []
    for order in paid_orders:
        payment = payments_by_order.get(order.id)
        if payment is None:
            unmatched_paid.append(order.id)
            continue
        if (
            payment.organization_id != organization_id
            or int(payment.amount_cents or 0) != int(order.amount_cents or 0)
            or str(payment.currency or "") != str(order.currency or "")
            or str(payment.payment_mode or "") != str(order.payment_mode or "")
        ):
            mismatched_payments.append(order.id)
    duplicate_intents = len(payments) - len({row.stripe_payment_intent_id for row in payments})
    return {
        "organization_id": organization_id,
        "order_count": len(orders),
        "payment_count": len(payments),
        "webhook_event_count": len(events),
        "paid_without_verified_payment": unmatched_paid,
        "mismatched_payments": mismatched_payments,
        "duplicate_payment_intents": max(duplicate_intents, 0),
        "reconciled": not unmatched_paid and not mismatched_payments and duplicate_intents <= 0,
        "live_charges_enabled": bool(live_charges_enabled()),
        "organization_scoped": True,
    }


def validate_deliverable(deliverable: dict[str, Any]) -> dict[str, Any]:
    kind = str(deliverable.get("kind") or "")
    failures: list[str] = []
    if kind == "website_assessment":
        if not str(deliverable.get("url") or "").startswith("https://"):
            failures.append("missing_https_url")
        if deliverable.get("execution") != "website_inspection":
            failures.append("website_inspection_not_executed")
        if deliverable.get("source") not in {"supplied_html", "fetched_public_html"}:
            failures.append("findings_only_refused")
        if deliverable.get("fabricated_rankings"):
            failures.append("fabricated_rankings")
        if "findings" not in deliverable:
            failures.append("missing_findings")
        if list(deliverable.get("findings") or []) and not list(deliverable.get("recommended_next_steps") or []):
            failures.append("missing_next_steps")
    elif kind == "spreadsheet_reconciliation":
        if int(deliverable.get("row_count") or 0) < 1:
            failures.append("empty_spreadsheet")
        if deliverable.get("execution") != "spreadsheet_validation":
            failures.append("spreadsheet_validation_not_executed")
        if "duplicate_keys" not in deliverable or "missing_values" not in deliverable:
            failures.append("missing_reconciliation_lists")
        if not list(deliverable.get("change_log") or []):
            failures.append("missing_change_log")
    elif kind == "workflow_assessment":
        if not deliverable.get("steps"):
            failures.append("missing_steps")
        if not deliverable.get("workflow_map"):
            failures.append("missing_workflow_map")
        if deliverable.get("implementation_included"):
            failures.append("implementation_must_be_quoted_separately")
        if deliverable.get("execution") != "workflow_validation":
            failures.append("workflow_validation_not_executed")
    elif kind == "research":
        if not deliverable.get("sources"):
            failures.append("missing_sources")
        if not deliverable.get("findings"):
            failures.append("missing_findings")
        if deliverable.get("fabricated"):
            failures.append("fabricated_research")
        if deliverable.get("execution") != "cited_research":
            failures.append("research_not_executed")
    else:
        failures.append("unsupported_deliverable")
    return {"passed": not failures, "failures": failures, "checked_at": _now()}


def _offer_record(db: Session, order: NovaMoneyMakerOrder) -> NovaMoneyMakerOffer | None:
    offer_id = str(order.offer_id or "").strip()
    if not offer_id:
        return None
    return (
        db.query(NovaMoneyMakerOffer)
        .filter(
            NovaMoneyMakerOffer.organization_id == order.organization_id,
            NovaMoneyMakerOffer.id == offer_id,
        )
        .one_or_none()
    )


def _draft_payload(offer: NovaMoneyMakerOffer) -> dict[str, Any]:
    try:
        draft = json.loads(offer.draft_json or "{}")
    except json.JSONDecodeError as exc:
        raise Batch2Error("Purchased offer mapping is unknown.", code="offer_unmapped") from exc
    if not isinstance(draft, dict):
        raise Batch2Error("Purchased offer mapping is unknown.", code="offer_unmapped")
    return draft


def _legacy_moneymaker_website_offer(offer: NovaMoneyMakerOffer, draft: dict[str, Any]) -> bool:
    """Older MoneyMaker drafts name the website inspection in the stored subject."""
    subject = str(draft.get("subject") or "").strip().lower()
    price = int(draft.get("price_cents") or offer.price_cents or 0)
    return "website inspection" in subject and price == int(offer.price_cents or 0) and price > 0


def resolve_purchased_offer(db: Session, order: NovaMoneyMakerOrder) -> dict[str, Any]:
    """Resolve the purchased service from the order and its stored offer record."""
    order_offer_id = str(order.offer_id or "").strip()
    if not order_offer_id:
        raise Batch2Error("Purchased offer mapping is unknown.", code="offer_unmapped")
    offer = _offer_record(db, order)
    candidates: set[str] = set()
    if order_offer_id in OFFER_SERVICE:
        candidates.add(order_offer_id)
    if offer is None:
        if order_offer_id not in OFFER_SERVICE:
            raise Batch2Error("Purchased offer mapping is unknown.", code="offer_unmapped")
    else:
        if int(offer.price_cents or 0) != int(order.amount_cents or 0):
            raise Batch2Error("Purchased offer amount does not match the order.", code="offer_amount_mismatch")
        draft = _draft_payload(offer)
        for key in DRAFT_OFFER_KEYS:
            raw = str(draft.get(key) or "").strip()
            if not raw or raw == order_offer_id:
                continue
            if raw not in OFFER_SERVICE:
                raise Batch2Error("Purchased offer mapping is unknown.", code="offer_unmapped")
            candidates.add(raw)
        if not candidates and _legacy_moneymaker_website_offer(offer, draft):
            candidates.add("moneymaker_website_inspection")
        if not candidates:
            raise Batch2Error("Purchased offer mapping is unknown.", code="offer_unmapped")
    services = {OFFER_SERVICE[item] for item in candidates}
    if len(services) != 1:
        raise Batch2Error("Purchased offer mapping is ambiguous.", code="offer_ambiguous")
    service = next(iter(services))
    allowed = set(SERVICE_ALIASES[service])
    allowed.add(order_offer_id)
    return {
        "service": service,
        "kind": SERVICE_KIND[service],
        "purchased_offer_id": order_offer_id,
        "allowed_offer_ids": allowed,
    }


def _purchased_offer_ids(db: Session, order: NovaMoneyMakerOrder) -> set[str]:
    return set(resolve_purchased_offer(db, order)["allowed_offer_ids"])


def _verified_payment(db: Session, organization_id: str, order: NovaMoneyMakerOrder) -> NovaMoneyMakerPayment:
    payment = (
        db.query(NovaMoneyMakerPayment)
        .filter(
            NovaMoneyMakerPayment.organization_id == organization_id,
            NovaMoneyMakerPayment.order_id == order.id,
            NovaMoneyMakerPayment.status == "verified",
        )
        .one_or_none()
    )
    if payment is None:
        raise Batch2Error("Fulfillment requires a verified organization-scoped payment record.", code="payment_unverified")
    if int(payment.amount_cents or 0) != int(order.amount_cents or 0):
        raise Batch2Error("Payment amount does not match the order.", code="payment_amount_mismatch")
    if str(payment.currency or "") != str(order.currency or ""):
        raise Batch2Error("Payment currency does not match the order.", code="payment_currency_mismatch")
    if str(payment.payment_mode or "") != str(order.payment_mode or ""):
        raise Batch2Error("Payment mode does not match the order.", code="payment_mode_mismatch")
    return payment


def _delivery_class(db: Session, order: NovaMoneyMakerOrder, payment: NovaMoneyMakerPayment) -> str:
    prospect = (
        db.query(NovaMoneyMakerProspect)
        .filter(
            NovaMoneyMakerProspect.organization_id == order.organization_id,
            NovaMoneyMakerProspect.id == order.prospect_id,
        )
        .one_or_none()
    )
    consent = classify_consent(prospect) if prospect is not None else "none"
    lane = classify_payment_lane(payment.payment_mode)
    if lane == "ACTUAL" and consent == "genuine":
        return "genuine_customer_delivery"
    if lane == "SIMULATED" or str(payment.payment_mode or "").lower() == "simulated":
        return "simulated_delivery"
    return "generated_deliverable"


def _persist_recovery(
    db: Session,
    existing: NovaCommercialDelivery | None,
    organization_id: str,
    order_id: str,
    offer_id: str,
) -> None:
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
    payment = _verified_payment(db, organization_id, order)
    resolved = resolve_purchased_offer(db, order)
    requested = str(offer_id or "").strip()
    if requested not in resolved["allowed_offer_ids"]:
        raise Batch2Error("Fulfillment offer does not match the purchased offer.", code="offer_mismatch")
    requested_service = OFFER_SERVICE.get(requested)
    if requested_service is not None and requested_service != resolved["service"]:
        raise Batch2Error("Fulfillment offer does not match the purchased offer.", code="offer_mismatch")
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
    if (
        existing is not None
        and existing.status == "recovery_required"
        and int(existing.recovery_count or 0) >= MAX_RECOVERY_ATTEMPTS
    ):
        raise Batch2Error("Recovery retry limit reached.", code="recovery_limit")
    kind = str(resolved["kind"] or "")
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
    delivery_class = _delivery_class(db, order, payment)
    store_ops_report(
        organization_id,
        {
            "commercial_fulfillment": {
                "order_id": order_id,
                "offer_id": offer_id,
                "delivery_class": delivery_class,
                "assigned_agent": "operations",
            },
            "automatic_outreach": False,
        },
    )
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
            delivery_class=delivery_class,
            payment_id=payment.id,
            acceptance_evidence_ref="",
            created_at=now,
            updated_at=now,
        )
        db.add(existing)
    else:
        existing.status = "delivered"
        existing.offer_id = offer_id
        existing.quality_json = json.dumps(quality)
        existing.deliverable_json = json.dumps(deliverable)
        existing.recovery_count = int(existing.recovery_count or 0) + (1 if recover else 0)
        existing.customer_accepted = False
        existing.delivery_class = delivery_class
        existing.payment_id = payment.id
        existing.acceptance_evidence_ref = ""
        existing.updated_at = now
    try:
        db.commit()
    except Exception:
        db.rollback()
        replay = (
            db.query(NovaCommercialDelivery)
            .filter(
                NovaCommercialDelivery.organization_id == organization_id,
                NovaCommercialDelivery.order_id == order_id,
            )
            .one_or_none()
        )
        if replay is not None and replay.status == "delivered":
            payload = _delivery_dict(replay)
            payload["duplicate"] = True
            return payload
        raise
    payload = _delivery_dict(existing)
    payload["duplicate"] = False
    payload["live_charge"] = False
    payload["payment_id"] = payment.id
    return payload


def accept_delivery(
    db: Session,
    organization_id: str,
    order_id: str,
    *,
    accepted: bool,
    evidence_ref: str = "",
) -> dict[str, Any]:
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
    evidence = str(evidence_ref or "").strip()
    if len(evidence) < 8:
        raise Batch2Error("Verified customer acceptance evidence is required.", code="acceptance_evidence_required")
    if row.customer_accepted and row.acceptance_evidence_ref == evidence:
        payload = _delivery_dict(row)
        payload["duplicate"] = True
        return payload
    row.customer_accepted = True
    row.acceptance_evidence_ref = evidence[:240]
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
    if delivery is None or not delivery.customer_accepted or len(str(delivery.acceptance_evidence_ref or "")) < 8:
        raise Batch2Error(
            "Genuine past performance requires verified customer acceptance evidence.",
            code="acceptance_evidence_required",
        )
    if str(delivery.delivery_class or "") != "genuine_customer_delivery":
        raise Batch2Error(
            "Simulated delivery and generated TEST deliverables cannot enter the genuine vault.",
            code="genuine_delivery_required",
        )
    payment = (
        db.query(NovaMoneyMakerPayment)
        .filter(
            NovaMoneyMakerPayment.organization_id == organization_id,
            NovaMoneyMakerPayment.order_id == order_id,
            NovaMoneyMakerPayment.status == "verified",
        )
        .one_or_none()
    )
    if payment is None or classify_payment_lane(payment.payment_mode) != "ACTUAL":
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
    record["acceptance_evidence_ref"] = delivery.acceptance_evidence_ref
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
    }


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
        same_amount = int(existing.amount_cents or 0) == amount
        same_category = str(existing.category or "") == str(category or "operations")[:80]
        if not same_amount or not same_category:
            raise Batch2Error(
                "Expense evidence reference already exists with a different amount or category.",
                code="expense_evidence_conflict",
                http_status=409,
            )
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


def financial_report(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_commercial_revenue_schema(db.get_bind())
    lanes = revenue_lanes(db, organization_id)
    expenses_cents = 0
    expense_count = 0
    expense_source = "no_verified_expense_records"
    recorded = (
        db.query(NovaCommercialExpense)
        .filter(NovaCommercialExpense.organization_id == organization_id)
        .all()
    )
    if recorded:
        expenses_cents = sum(int(row.amount_cents or 0) for row in recorded)
        expense_count = len(recorded)
        expense_source = "owner_recorded_commercial_expenses"
    else:
        try:
            from app.core.nova.work_revenue.models import NovaWorkOpportunity

            rows = (
                db.query(NovaWorkOpportunity)
                .filter(NovaWorkOpportunity.organization_id == organization_id)
                .all()
            )
            work_recorded = [row for row in rows if row.expenses]
            if work_recorded:
                expenses_cents = sum(int(round(float(row.expenses or 0) * 100)) for row in work_recorded)
                expense_count = len(work_recorded)
                expense_source = "work_revenue_owner_recorded_expenses"
        except Exception:
            expenses_cents = 0
            expense_count = 0
    actual = int(lanes.get("actual_revenue_cents") or 0)
    refunded = int(lanes.get("actual_refunded_cents") or 0)
    # Refunded actual payments are already removed from actual revenue.
    net = actual - expenses_cents
    return {
        "organization_id": organization_id,
        "fabricated": False,
        "actual_revenue_cents": actual,
        "actual_refunded_cents": refunded,
        "expenses_cents": expenses_cents,
        "expense_source": expense_source,
        "expense_count": expense_count,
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
        "acceptance_evidence_ref": str(getattr(row, "acceptance_evidence_ref", "") or ""),
        "delivery_class": str(getattr(row, "delivery_class", "") or ""),
        "payment_id": str(getattr(row, "payment_id", "") or ""),
        "simulated_delivery": str(getattr(row, "delivery_class", "") or "") == "simulated_delivery",
        "generated_deliverable": str(getattr(row, "delivery_class", "") or "") == "generated_deliverable",
        "genuine_customer_delivery": str(getattr(row, "delivery_class", "") or "") == "genuine_customer_delivery",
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
