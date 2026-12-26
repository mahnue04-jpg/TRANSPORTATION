"""Public marketing lead-capture API — isolated from ride / dispatch / billing."""
from __future__ import annotations

import logging
import os
import time
from collections import defaultdict, deque
from datetime import timedelta
from threading import Lock

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import ROLE_ADMIN, ROLE_SUPER_ADMIN_SUPPORT, require_any_role
from app.core.nova.signup.isolation import is_nova_saas_customer_org
from app.db.session import get_db
from app.helpers import now
from app.modules.marketing.models import MarketingWebsiteLead, ensure_marketing_schema
from app.modules.marketing.notify import send_lead_notification
from app.modules.marketing.operations_billing import (
    AGENT_PLANS,
    AGENT_PRODUCT,
    agent_checkout_mode,
    checkout_payload,
    get_agent_stripe_client,
    plan_payload,
    verify_agent_webhook,
)
from app.core.nova.work_revenue.operations_commercial_mode import (
    resolve_operations_lifecycle_mode,
    resolve_operations_mode,
)
from app.core.nova.work_revenue.operations_revenue_recording import (
    record_operations_revenue_event,
)
from app.modules.marketing.starter_checkout_verification import starter_checkout_outcome
from app.modules.marketing.starter_entitlement_policy import transition_entitlement
from app.modules.marketing.starter_payment_intent import verified_starter_payment_intent
from app.modules.marketing.starter_reversal import REVERSALS, reversal_evidence
from app.modules.marketing.subscription_checkout_verification import (
    SUBSCRIPTION_PLANS,
    renewal_invoice_binding,
    renewal_invoice_matches,
    subscription_checkout_outcome,
    subscription_id_from_object,
)
from app.modules.marketing.schemas import MarketingLeadCreate
from app.responses import normalize_success


_SUBSCRIPTION_ACCESS_BLOCKS = {"canceled": 1, "refunded": 2, "disputed": 3}
_SUBSCRIPTION_LIFECYCLE = frozenset({
    "customer.subscription.updated",
    "customer.subscription.deleted",
})


def _operations_webhook_mode(*, lifecycle: bool = False) -> str | None:
    """Paid Starter confirmation. Lifecycle events do not require public sales."""
    resolver = resolve_operations_lifecycle_mode if lifecycle else resolve_operations_mode
    return resolver(
        staging_flags=("NOVA_OPERATIONS_STARTER_BINDING_ENABLED",),
        live_flags=("NOVA_OPERATIONS_STARTER_BINDING_LIVE_ENABLED",),
    )


def _subscription_webhook_mode(*, lifecycle: bool = False) -> str | None:
    resolver = resolve_operations_lifecycle_mode if lifecycle else resolve_operations_mode
    return resolver(
        staging_flags=("NOVA_OPERATIONS_SUBSCRIPTION_WEBHOOK_STAGING_ENABLED",),
        live_flags=("NOVA_OPERATIONS_SUBSCRIPTION_WEBHOOK_LIVE_ENABLED",),
    )


def _mode_ready(mode: str | None, event: dict, *, checkout_mode: str) -> bool:
    expected_live = mode == "live"
    return not (
        mode is None
        or event.get("livemode") is not expected_live
        or checkout_mode != ("live" if expected_live else "test")
    )


def _stripe_customer(value) -> str | None:
    if isinstance(value, dict):
        value = value.get("id")
    if isinstance(value, str) and value.startswith("cus_"):
        return value
    return None


def _revoke_subscription_access(lead, state: str) -> None:
    """Move subscription access only toward a stronger block. Never restore it."""
    current = _SUBSCRIPTION_ACCESS_BLOCKS.get(str(lead.payment_status or ""), 0)
    if _SUBSCRIPTION_ACCESS_BLOCKS[state] >= current:
        lead.payment_status = state


def _subscription_plan_for_amount(amount) -> str | None:
    if type(amount) is not int or amount <= 0:
        return None
    for plan in ("launch_99", "business_299"):
        if int(AGENT_PLANS[plan]["amount_cents"]) == amount:
            return plan
    return None


def _apply_subscription_reversal(db: Session, event: dict, obj: dict, state: str) -> dict | None:
    """Revoke one exact $99 or $299 order. Return None when this is not that order."""
    amount = obj.get("amount_refunded") if state == "refunded" else obj.get("amount")
    plan = _subscription_plan_for_amount(amount)
    customer = _stripe_customer(obj.get("customer"))
    if plan is None or customer is None:
        return None
    mode = _subscription_webhook_mode(lifecycle=True)
    if not _mode_ready(mode, event, checkout_mode=agent_checkout_mode()):
        return {"ok": True, "handled": False, "result": "subscription_confirmation_gated"}
    matches = db.query(MarketingWebsiteLead).filter(
        MarketingWebsiteLead.lead_type == "anonymous_operations",
        MarketingWebsiteLead.service_plan == plan,
        MarketingWebsiteLead.stripe_customer_id == customer,
    ).with_for_update().limit(2).all()
    matches = [lead for lead in matches if lead.stripe_subscription_id]
    if len(matches) != 1:
        return None
    lead = matches[0]
    _revoke_subscription_access(lead, "disputed" if state == "disputed" else "refunded")
    record_operations_revenue_event(
        db, event_id=str(event.get("id") or ""), event_type=str(event.get("type") or ""),
        lead_id=lead.id, plan=plan, obj=obj, lifecycle=True,
    )
    db.commit()
    return {"ok": True, "handled": True, "result": "subscription_access_revoked", "mode": mode}


def _apply_subscription_lifecycle(db: Session, event: dict, obj: dict) -> dict:
    """Store cancellation without creating a charge or a second revenue row."""
    metadata = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
    product = str(metadata.get("nova_product") or "")
    if product and product != AGENT_PRODUCT:
        return {"ok": True, "handled": False, "result": "unrelated"}
    mode = _subscription_webhook_mode(lifecycle=True)
    if not _mode_ready(mode, event, checkout_mode=agent_checkout_mode()):
        return {"ok": True, "handled": False, "result": "subscription_confirmation_gated"}
    subscription = obj.get("id")
    customer = _stripe_customer(obj.get("customer"))
    if not isinstance(subscription, str) or not subscription.startswith("sub_") or customer is None:
        if product == AGENT_PRODUCT:
            raise HTTPException(status_code=503, detail="Subscription lifecycle identity required")
        return {"ok": True, "handled": False, "result": "unrelated"}
    matches = db.query(MarketingWebsiteLead).filter(
        MarketingWebsiteLead.lead_type == "anonymous_operations",
        MarketingWebsiteLead.service_plan.in_(SUBSCRIPTION_PLANS),
        MarketingWebsiteLead.stripe_subscription_id == subscription,
        MarketingWebsiteLead.stripe_customer_id == customer,
    ).with_for_update().limit(2).all()
    if len(matches) != 1:
        db.rollback()
        if product == AGENT_PRODUCT:
            raise HTTPException(status_code=503, detail="Unique subscription lifecycle binding required")
        return {"ok": True, "handled": False, "result": "unrelated"}
    lead = matches[0]
    event_type = str(event.get("type") or "")
    status = str(obj.get("status") or "")
    if event_type == "customer.subscription.deleted" or status in {
        "canceled", "cancelled", "unpaid", "incomplete_expired",
    }:
        _revoke_subscription_access(lead, "canceled")
        result = "subscription_access_revoked"
    elif status == "active" and obj.get("cancel_at_period_end") is True and lead.payment_status == "paid":
        result = "cancel_scheduled"
    else:
        result = "subscription_update_ignored"
    db.commit()
    return {"ok": True, "handled": True, "result": result, "mode": mode, "lead_id": lead.id}

logger = logging.getLogger("amicor.marketing.routes")

router = APIRouter(prefix="/api/marketing", tags=["marketing"])

_RATE_LOCK = Lock()
_RATE_HITS: dict[str, deque[float]] = defaultdict(deque)
_RATE_LIMIT = 8
_RATE_WINDOW_SEC = 600
_DUPLICATE_WINDOW = timedelta(minutes=10)


class MarketingLeadStatusUpdate(BaseModel):
    status: str


def _require_internal_marketing_admin(
    user=Depends(require_any_role(ROLE_ADMIN, ROLE_SUPER_ADMIN_SUPPORT)),
    db: Session = Depends(get_db),
):
    organization_id = str(getattr(user, "organization_id", "") or "").strip()
    if organization_id and is_nova_saas_customer_org(db, organization_id):
        raise HTTPException(status_code=403, detail="Internal marketing access required")
    return user


def _lead_out(row: MarketingWebsiteLead) -> dict:
    return {
        "lead_id": row.id,
        "lead_type": row.lead_type,
        "status": row.status,
        "organization_name": row.organization_name,
        "contact_name": row.contact_name,
        "work_email": row.work_email,
        "phone": row.phone,
        "preferred_contact_method": row.preferred_contact_method,
        "subject": row.subject,
        "message": row.message,
        "service_plan": row.service_plan,
        "lead_source": row.lead_source,
        "notify_status": row.notify_status,
        "payment_status": row.payment_status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _client_ip(request: Request) -> str:
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if forwarded:
        return forwarded[:128]
    if request.client and request.client.host:
        return request.client.host[:128]
    return "unknown"


def _rate_limited(ip: str) -> bool:
    current = time.time()
    with _RATE_LOCK:
        bucket = _RATE_HITS[ip]
        while bucket and current - bucket[0] > _RATE_WINDOW_SEC:
            bucket.popleft()
        if len(bucket) >= _RATE_LIMIT:
            return True
        bucket.append(current)
        return False


def _find_recent_duplicate(db: Session, payload: MarketingLeadCreate) -> MarketingWebsiteLead | None:
    cutoff = now() - _DUPLICATE_WINDOW
    query = (
        db.query(MarketingWebsiteLead)
        .filter(MarketingWebsiteLead.work_email == payload.work_email)
        .filter(MarketingWebsiteLead.lead_type == payload.lead_type)
        .filter(MarketingWebsiteLead.created_at >= cutoff)
        .order_by(MarketingWebsiteLead.created_at.desc())
    )
    return query.first()


@router.post("/leads")
def create_marketing_lead(
    payload: MarketingLeadCreate,
    request: Request,
    db: Session = Depends(get_db),
):
    """Accept provider/contact interest leads from the public website."""
    ensure_marketing_schema()

    # Silent honeypot acceptance (no DB write) to avoid teaching bots.
    if (payload.website or "").strip():
        return normalize_success(
            data={"accepted": True, "lead_id": None, "spam_filtered": True},
        )

    if payload.lead_type == "provider_interest":
        if not payload.organization_name:
            raise HTTPException(status_code=422, detail="Organization name is required")
        if not payload.organization_type:
            raise HTTPException(status_code=422, detail="Organization type is required")
        if not payload.consent:
            raise HTTPException(status_code=422, detail="Consent is required")
        if not (payload.transportation_needs or "").strip():
            raise HTTPException(status_code=422, detail="Transportation needs are required")

    if payload.lead_type == "contact":
        if not payload.consent:
            raise HTTPException(status_code=422, detail="Consent is required")
        if not (payload.message or "").strip():
            raise HTTPException(status_code=422, detail="Message is required")

    if payload.lead_type == "anonymous_operations":
        if not payload.consent:
            raise HTTPException(status_code=422, detail="Consent is required")
        if not (payload.message or "").strip():
            raise HTTPException(status_code=422, detail="Work description is required")
        if not payload.service_plan:
            raise HTTPException(status_code=422, detail="Choose a starting service option")

    ip = _client_ip(request)
    if _rate_limited(ip):
        raise HTTPException(status_code=429, detail="Too many submissions. Please try again later.")

    try:
        duplicate = _find_recent_duplicate(db, payload)
        if duplicate is not None:
            logger.info(
                "marketing_lead_duplicate lead_id=%s lead_type=%s",
                duplicate.id,
                duplicate.lead_type,
            )
            return normalize_success(
                data={
                    "accepted": True,
                    "lead_id": duplicate.id,
                    "lead_type": duplicate.lead_type,
                    "status": duplicate.status,
                    "duplicate": True,
                    "payment_status": duplicate.payment_status,
                    "checkout_available": bool(
                        duplicate.lead_type == "anonymous_operations"
                        and duplicate.service_plan in {"starter_49", "launch_99", "business_299"}
                    ),
                    "email_notification": {"attempted": False, "sent": False, "reason": "duplicate"},
                },
            )

        lead_source = (payload.lead_source or payload.source_path or "website").strip()[:128]
        lead = MarketingWebsiteLead(
            lead_type=payload.lead_type,
            status="new",
            organization_name=payload.organization_name,
            contact_name=payload.contact_name,
            work_email=payload.work_email,
            phone=payload.phone,
            organization_type=payload.organization_type,
            estimated_monthly_rides=payload.estimated_monthly_rides,
            service_area=payload.service_area,
            transportation_needs=payload.transportation_needs,
            preferred_contact_method=payload.preferred_contact_method,
            subject=payload.subject,
            message=payload.message,
            consent=bool(payload.consent),
            lead_source=lead_source or "website",
            service_plan=payload.service_plan,
            source_path=payload.source_path or str(request.headers.get("referer") or "")[:256],
            user_agent=(request.headers.get("user-agent") or "")[:512],
            notify_status="pending",
            payment_status=(
                "not_required"
                if payload.lead_type == "anonymous_operations"
                and payload.service_plan in {"free_scope", "not_sure"}
                else "pending"
                if payload.lead_type == "anonymous_operations" and payload.service_plan
                else None
            ),
        )
        db.add(lead)
        db.commit()
        db.refresh(lead)
    except Exception as exc:
        logger.exception("marketing lead persist failed: %s", type(exc).__name__)
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to save your request right now.") from exc

    # Email is best-effort and must never fail the form after a successful save.
    notify_result = send_lead_notification(lead)
    try:
        lead.notify_status = "sent" if notify_result.get("sent") else str(notify_result.get("reason") or "skipped")[:32]
        db.add(lead)
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("marketing_lead_notify_status_update_failed lead_id=%s", lead.id)

    return normalize_success(
        data={
            "accepted": True,
            "lead_id": lead.id,
            "lead_type": lead.lead_type,
            "status": lead.status,
            "payment_status": lead.payment_status,
            "checkout_available": bool(
                lead.lead_type == "anonymous_operations"
                and lead.service_plan in {"starter_49", "launch_99", "business_299"}
            ),
            "duplicate": False,
            "email_notification": {
                "attempted": bool(notify_result.get("attempted")),
                "sent": bool(notify_result.get("sent")),
                "reason": notify_result.get("reason"),
            },
        },
    )




@router.get("/nova-agent/checkout-status")
def nova_agent_checkout_status():
    """Public non-secret launch status for the Operations Agent payment lane."""
    return {
        "product": "Nova Anonymous Operations Agent",
        "mode": agent_checkout_mode(),
        "plans": {
            key: {
                "label": spec["label"],
                "amount_cents": int(spec["amount_cents"]),
                "checkout_required": spec["mode"] in {"payment", "subscription"},
                "billing_mode": spec["mode"],
            }
            for key, spec in AGENT_PLANS.items()
        },
    }


@router.post("/leads/{lead_id}/checkout")
def create_nova_agent_checkout(
    lead_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """Create Stripe Checkout only for a saved paid Operations Agent request."""
    ensure_marketing_schema()
    if _rate_limited("nova-agent-checkout:" + _client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many checkout attempts. Please try again later.")

    lead = db.get(MarketingWebsiteLead, lead_id)
    if lead is None or lead.lead_type != "anonymous_operations":
        raise HTTPException(status_code=404, detail="Operations Agent request not found")
    if not lead.consent:
        raise HTTPException(status_code=422, detail="Consent is required before checkout")

    try:
        plan = plan_payload(str(lead.service_plan or ""))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if plan["mode"] not in {"payment", "subscription"}:
        raise HTTPException(status_code=422, detail="This starting option does not require checkout")

    checkout_mode = agent_checkout_mode()
    from app.core.nova.work_revenue.operations_authenticated_checkout import authenticated_starter_lead_allowed
    if checkout_mode == "live_gated" or (
        checkout_mode == "live" and (
            lead.service_plan != "starter_49" or not authenticated_starter_lead_allowed(str(lead.id))
        )
    ):
        raise HTTPException(status_code=503, detail="Secure checkout is not available yet.")

    if lead.checkout_url and lead.stripe_checkout_session_id and lead.payment_status == "pending":
        if checkout_mode in {"live", "test"} and not lead.stripe_checkout_session_id.startswith(f"cs_{checkout_mode}_"):
            raise HTTPException(status_code=409, detail="Existing checkout belongs to a different Stripe mode.")
        return {
            "checkout_url": lead.checkout_url,
            "checkout_session_id": lead.stripe_checkout_session_id,
            "payment_status": lead.payment_status,
            "plan": lead.service_plan,
            "mode": agent_checkout_mode(),
        }

    try:
        client = get_agent_stripe_client()
        customer = client.create_customer(
            payload={
                "email": lead.work_email,
                "name": lead.contact_name,
                "metadata": {
                    "nova_product": AGENT_PRODUCT,
                    "nova_agent_lead_id": lead.id,
                },
            },
            idempotency_key=f"nova-agent-customer:{lead.id}",
        )
        customer_id = str(customer.get("id") or "").strip()
        if not customer_id:
            raise RuntimeError("Stripe customer was not created")
        payload = checkout_payload(
            lead_id=lead.id,
            email=lead.work_email,
            plan_key=str(lead.service_plan),
            customer_id=customer_id,
        )
        session = client.create_checkout_session(
            payload=payload,
            idempotency_key=f"nova-agent-checkout:{lead.id}:{lead.service_plan}",
        )
        session_id = str(session.get("id") or "").strip()
        checkout_url = str(session.get("url") or "").strip()
        if not session_id or not checkout_url:
            raise RuntimeError("Stripe Checkout session was not created")
    except Exception as exc:
        logger.warning("nova_agent_checkout_failed lead_id=%s exc_type=%s", lead.id, type(exc).__name__)
        raise HTTPException(status_code=503, detail="Secure checkout is not available yet.") from exc

    lead.stripe_customer_id = customer_id
    lead.stripe_checkout_session_id = session_id
    lead.checkout_url = checkout_url
    lead.payment_status = "pending"
    db.commit()
    return {
        "checkout_url": checkout_url,
        "checkout_session_id": session_id,
        "payment_status": "pending",
        "plan": lead.service_plan,
        "mode": agent_checkout_mode(),
    }


@router.post("/nova-agent/stripe/webhook")
async def nova_agent_stripe_webhook(
    request: Request,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
    db: Session = Depends(get_db),
):
    """Confirm Operations Agent payment state from Stripe; never executes client work."""
    ensure_marketing_schema()
    raw = await request.body()
    try:
        event = verify_agent_webhook(raw, stripe_signature)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    event_type = str(event.get("type") or "")
    data = event.get("data") if isinstance(event.get("data"), dict) else {}
    obj = data.get("object") if isinstance(data, dict) and isinstance(data.get("object"), dict) else {}
    # Refund/dispute objects need not carry checkout metadata. Match only the
    # exact previously verified PaymentIntent, and serialize with success updates.
    if event_type in REVERSALS:
        mode = _operations_webhook_mode(lifecycle=True)
        expected_live = mode == "live"
        if not _mode_ready(mode, event, checkout_mode=agent_checkout_mode()):
            return {"ok": True, "handled": False, "result": "starter_confirmation_gated"}
        evidence = reversal_evidence(event_type, obj, expected_livemode=expected_live)
        if evidence is None:
            return {"ok": True, "handled": False, "result": "reversal_evidence_unverified"}
        intent, state = evidence
        matches = db.query(MarketingWebsiteLead).filter(
            MarketingWebsiteLead.lead_type == "anonymous_operations",
            MarketingWebsiteLead.service_plan == "starter_49",
            MarketingWebsiteLead.starter_payment_intent_id == intent,
        ).with_for_update().limit(2).all()
        if len(matches) != 1:
            if len(matches) == 0:
                subscription_reversal = _apply_subscription_reversal(
                    db, event, obj, state,
                )
                if subscription_reversal is not None:
                    return subscription_reversal
            db.rollback()
            # Retry unmatched events rather than acknowledge a reversal that
            # might have arrived before the checkout success notification.
            raise HTTPException(status_code=503, detail="Unique Starter reversal binding required")
        matched = matches[0]
        if (not matched.starter_paid_session_id
                or matched.starter_paid_session_id != matched.stripe_checkout_session_id
                or not matched.stripe_customer_id):
            db.rollback()
            raise HTTPException(status_code=503, detail="Starter reversal checkout binding required")
        customer = obj.get("customer")
        if customer is not None and customer != matched.stripe_customer_id:
            db.rollback()
            return {"ok": True, "handled": False, "result": "reversal_customer_mismatch"}
        matched.starter_entitlement_state = transition_entitlement(
            matched.starter_entitlement_state, state,
        )
        record_operations_revenue_event(
            db, event_id=str(event.get("id") or ""), event_type=event_type,
            lead_id=matched.id, plan="starter_49", obj=obj, lifecycle=True,
        )
        db.commit()
        return {"ok": True, "handled": True, "result": "starter_entitlement_blocked", "mode": mode}

    if event_type == "invoice.paid":
        # Checkout owns first-payment confirmation. Renewal events do not
        # create orders, elevate lead status, or reactivate revoked access.
        binding = renewal_invoice_binding(obj)
        if binding is None:
            return {"ok": True, "handled": False, "result": "not_verified_renewal"}
        mode = _subscription_webhook_mode(lifecycle=True)
        expected_live = mode == "live"
        if not _mode_ready(mode, event, checkout_mode=agent_checkout_mode()):
            return {"ok": True, "handled": False, "result": "subscription_confirmation_gated"}
        subscription, customer = binding
        matches = (
            db.query(MarketingWebsiteLead)
            .filter(
                MarketingWebsiteLead.lead_type == "anonymous_operations",
                MarketingWebsiteLead.service_plan.in_(SUBSCRIPTION_PLANS),
                MarketingWebsiteLead.stripe_subscription_id == subscription,
                MarketingWebsiteLead.stripe_customer_id == customer,
            ).with_for_update().populate_existing().limit(2).all()
        )
        if len(matches) != 1 or not matches[0].stripe_checkout_session_id:
            db.rollback()
            return {"ok": True, "handled": False, "result": "renewal_order_unbound"}
        lead = matches[0]
        if not renewal_invoice_matches(lead.service_plan, obj, expected_livemode=expected_live):
            db.rollback()
            return {"ok": True, "handled": False, "result": "renewal_invoice_mismatch"}
        # Persist the canonical subscription reference, even on newer Stripe
        # invoice versions where it is not a top-level property.
        written = record_operations_revenue_event(
            db, event_id=str(event.get("id") or ""), event_type=event_type,
            lead_id=lead.id, plan=lead.service_plan, obj={**obj, "subscription": subscription},
            amount_cents=obj["amount_paid"], lifecycle=True,
        )
        db.commit()
        return {"ok": True, "handled": True, "result": "renewal_processed",
                "revenue_recorded": written}

    if event_type in _SUBSCRIPTION_LIFECYCLE:
        return _apply_subscription_lifecycle(db, event, obj)

    metadata = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
    if str(metadata.get("nova_product") or "") != AGENT_PRODUCT:
        return {"ok": True, "handled": False, "result": "unrelated"}

    lead_id = str(metadata.get("nova_agent_lead_id") or obj.get("client_reference_id") or "").strip()
    lead = (db.query(MarketingWebsiteLead).filter(MarketingWebsiteLead.id == lead_id)
            .with_for_update().populate_existing().one_or_none()) if lead_id else None
    if lead is None or lead.lead_type != "anonymous_operations":
        return {"ok": True, "handled": False, "result": "lead_not_found"}

    # A signed webhook must also match the exact stored Starter checkout,
    # customer, 4,900-cent USD payment, and plan. Invoice events can never
    # authorize the one-time Starter Task.
    if lead.service_plan == "starter_49":
        mode = _operations_webhook_mode(lifecycle=True)
        expected_live = mode == "live"
        if not _mode_ready(mode, event, checkout_mode=agent_checkout_mode()):
            return {"ok": True, "handled": False, "result": "starter_confirmation_gated"}
        outcome = starter_checkout_outcome(lead, event_type, obj, metadata)
        if outcome == "paid":
            # Signed checkout identity is already matched above. A unique,
            # durable PaymentIntent is required before this order can ever
            # authorize a paid customer task. Fail closed on missing/conflicting
            # identifiers, including replayed or out-of-order events.
            intent = verified_starter_payment_intent(
                obj, lead.starter_payment_intent_id,
            )
            if intent is None:
                return {"ok": True, "handled": False, "result": "starter_payment_intent_unverified"}
            lead.starter_payment_intent_id = intent
            lead.payment_status = "paid"
            lead.starter_paid_session_id = str(obj["id"])
            lead.starter_entitlement_state = transition_entitlement(
                lead.starter_entitlement_state, "paid",
            )
            # A delayed Stripe success may confirm history, but never
            # restore an entitlement that was revoked for refund or dispute.
            if lead.starter_entitlement_state == "active":
                lead.status = "qualified"
            record_operations_revenue_event(
                db, event_id=str(event.get("id") or ""), event_type=event_type,
                lead_id=lead.id, plan="starter_49", obj=obj, amount_cents=4900,
                lifecycle=True,
            )
            db.commit()
            return {"ok": True, "handled": True, "result": "paid", "lead_id": lead.id, "mode": mode}
        if outcome in {"pending", "failed", "expired"}:
            lead.payment_status = outcome
            db.commit()
            return {"ok": True, "handled": True, "result": outcome, "lead_id": lead.id, "mode": mode}
        return {"ok": True, "handled": False, "result": outcome}

    if lead.service_plan in {"launch_99", "business_299"}:
        mode = _subscription_webhook_mode(lifecycle=True)
        expected_live = mode == "live"
        if not _mode_ready(mode, event, checkout_mode=agent_checkout_mode()):
            return {"ok": True, "handled": False, "result": "subscription_confirmation_gated"}
        outcome = subscription_checkout_outcome(
            lead, event_type, obj, metadata, expected_livemode=expected_live,
        )
        if outcome == "paid":
            subscription = subscription_id_from_object(obj)
            if not subscription or (lead.stripe_subscription_id and lead.stripe_subscription_id != subscription):
                return {"ok": True, "handled": False, "result": "subscription_id_unverified"}
            if lead.payment_status in _SUBSCRIPTION_ACCESS_BLOCKS:
                record_operations_revenue_event(
                    db, event_id=str(event.get("id") or ""), event_type=event_type,
                    lead_id=lead.id, plan=lead.service_plan, obj=obj, lifecycle=True,
                )
                db.commit()
                return {"ok": True, "handled": True, "result": "subscription_access_revoked", "lead_id": lead.id, "mode": mode}
            lead.stripe_subscription_id = subscription
            lead.payment_status = "paid"
            lead.status = "qualified"
            record_operations_revenue_event(
                db, event_id=str(event.get("id") or ""), event_type=event_type,
                lead_id=lead.id, plan=lead.service_plan, obj=obj, lifecycle=True,
            )
            db.commit()
            return {"ok": True, "handled": True, "result": "paid", "lead_id": lead.id, "mode": mode}
        if outcome in {"pending", "failed", "expired"}:
            lead.payment_status = outcome
            db.commit()
            return {"ok": True, "handled": True, "result": outcome, "lead_id": lead.id, "mode": mode}
        return {"ok": True, "handled": False, "result": outcome}

    # Free Scope Check and review-only leads never receive paid confirmation here.
    return {"ok": True, "handled": False, "result": "non_billable_plan"}

@router.get("/admin/leads")
def list_marketing_leads(
    lead_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _admin=Depends(_require_internal_marketing_admin),
    db: Session = Depends(get_db),
):
    """Internal lead inbox. Never exposed to Nova SaaS customer tenants."""
    ensure_marketing_schema()
    query = db.query(MarketingWebsiteLead)
    if lead_type:
        query = query.filter(MarketingWebsiteLead.lead_type == lead_type)
    if status:
        query = query.filter(MarketingWebsiteLead.status == status)
    rows = query.order_by(MarketingWebsiteLead.created_at.desc()).limit(limit).all()
    return {"count": len(rows), "leads": [_lead_out(row) for row in rows]}


@router.get("/admin/leads/{lead_id}")
def get_marketing_lead(
    lead_id: str,
    _admin=Depends(require_any_role(ROLE_ADMIN, ROLE_SUPER_ADMIN_SUPPORT)),
    db: Session = Depends(get_db),
):
    ensure_marketing_schema()
    row = db.get(MarketingWebsiteLead, lead_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    return _lead_out(row)


@router.patch("/admin/leads/{lead_id}/status")
def update_marketing_lead_status(
    lead_id: str,
    payload: MarketingLeadStatusUpdate,
    _admin=Depends(require_any_role(ROLE_ADMIN, ROLE_SUPER_ADMIN_SUPPORT)),
    db: Session = Depends(get_db),
):
    ensure_marketing_schema()
    status = str(payload.status or "").strip().lower()
    if status not in {"new", "contacted", "qualified", "closed"}:
        raise HTTPException(status_code=422, detail="Unsupported lead status")
    row = db.get(MarketingWebsiteLead, lead_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    row.status = status
    db.commit()
    db.refresh(row)
    return _lead_out(row)
