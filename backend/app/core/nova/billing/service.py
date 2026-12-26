"""Nova tenant subscription checkout, portal, webhooks, and access foundation."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.auth import (
    ROLE_ADMIN,
    ROLE_OPERATIONS_CUSTOMER,
    ROLE_SUPER_ADMIN_SUPPORT,
    UserContext,
    normalize_role,
)
from app.core.nova.billing.operations_catalog import LIVE_OPERATIONS_PRICES
from app.core.nova.billing.models import (
    NovaBillingRevenueEvent,
    NovaBillingWebhookEvent,
    NovaTenantSubscription,
)
from app.core.nova.billing.plans import (
    ACCESS_STATUSES,
    BILLING_ROLES,
    PLAN_KEYS,
    PLAN_STARTER,
    STATUS_ACTIVE,
    STATUS_CANCELLED,
    STATUS_EXPIRED,
    STATUS_INCOMPLETE,
    STATUS_PAST_DUE,
    STATUS_TRIALING,
    STRIPE_STATUS_MAP,
    nova_free_trial_days,
    nova_checkout_trial_enabled,
    nova_past_due_has_access,
    nova_subscription_enforcement_enabled,
    price_id_for_plan,
    public_cancel_url,
    public_portal_return_url,
    public_success_url,
)
from app.core.nova.billing.schema_ensure import ensure_nova_billing_schema
from app.core.nova.billing.stripe_client import (
    get_nova_billing_stripe_client,
    nova_billing_webhook_secret,
    sanitize_stripe_error,
)
from app.core.nova.signup.stripe_client import (
    is_live_stripe_key,
    nova_live_stripe_enabled,
    stripe_secret_key,
)
from app.helpers import now

logger = logging.getLogger("amicor.nova.billing")


class BillingError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def nova_subscription_has_access(
    status: str | None,
    *,
    enforcement: bool | None = None,
    past_due_access: bool | None = None,
) -> bool:
    """Phase 1 foundation only. Default enforcement is OFF so existing Nova access stays open."""
    if enforcement is None:
        enforcement = nova_subscription_enforcement_enabled()
    if not enforcement:
        return True
    normalized = str(status or "").strip().lower()
    if normalized in ACCESS_STATUSES:
        return True
    if normalized == STATUS_PAST_DUE:
        if past_due_access is None:
            past_due_access = nova_past_due_has_access()
        return bool(past_due_access)
    return False


def _require_billing_role(user: UserContext) -> None:
    role = normalize_role(user.role)
    if role not in BILLING_ROLES and role not in {ROLE_ADMIN, ROLE_SUPER_ADMIN_SUPPORT}:
        raise BillingError("Owner or admin role required", status_code=403)


def _tenant_id(user: UserContext, requested: str | None = None) -> str:
    tenant_id = str(user.organization_id or "").strip()
    if not tenant_id:
        raise BillingError("Tenant is required", status_code=403)
    if requested and str(requested).strip() and str(requested).strip() != tenant_id:
        raise BillingError("Cross-tenant billing is not allowed", status_code=403)
    return tenant_id


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _dt(value: Any) -> datetime | None:
    if value in (None, "", 0):
        return None
    if isinstance(value, datetime):
        return _aware(value)
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def _map_status(raw: str | None, *, deleted: bool = False) -> str:
    if deleted:
        return STATUS_CANCELLED
    mapped = STRIPE_STATUS_MAP.get(str(raw or "").strip().lower())
    return mapped or STATUS_INCOMPLETE


def _get_or_create_row(db: Session, tenant_id: str) -> NovaTenantSubscription:
    row = (
        db.query(NovaTenantSubscription)
        .filter(NovaTenantSubscription.tenant_id == tenant_id)
        .first()
    )
    if row is not None:
        return row
    row = NovaTenantSubscription(tenant_id=tenant_id, subscription_status=STATUS_INCOMPLETE)
    db.add(row)
    db.flush()
    return row


def _trial_eligible(row: NovaTenantSubscription) -> bool:
    if row.trial_used:
        return False
    if row.trial_started_at is not None:
        return False
    if row.subscription_status in {STATUS_TRIALING, STATUS_ACTIVE, STATUS_PAST_DUE, STATUS_CANCELLED, STATUS_EXPIRED}:
        return False
    return True


def _require_stripe_mode() -> None:
    """Require Stripe config while keeping live mode fail-closed by default."""
    from app.core.nova.billing.stripe_client import get_nova_billing_stripe_override

    if get_nova_billing_stripe_override() is not None:
        return
    secret = stripe_secret_key()
    if not secret:
        raise BillingError("Stripe key is not configured for Nova billing", status_code=503)
    if is_live_stripe_key(secret) and not nova_live_stripe_enabled():
        raise BillingError(
            "Live Stripe key detected but NOVA_STRIPE_LIVE_ENABLED is not explicitly enabled",
            status_code=503,
        )


def start_checkout(
    db: Session,
    *,
    user: UserContext,
    plan_key: str,
    tenant_id: str | None = None,
    operations_customer_purchase: bool = False,
) -> dict[str, Any]:
    """Open a tenant checkout.

    Billing administration remains limited to owner and administrator roles.
    A verified Operations customer may purchase only the Starter plan, and
    only for the organization already bound to that customer.
    """
    ensure_nova_billing_schema()
    plan = str(plan_key or "").strip().lower()
    if operations_customer_purchase:
        if plan != PLAN_STARTER or normalize_role(user.role) != ROLE_OPERATIONS_CUSTOMER:
            raise BillingError("Owner or admin role required", status_code=403)
    else:
        _require_billing_role(user)
    tenant = _tenant_id(user, tenant_id)
    if plan not in PLAN_KEYS:
        raise BillingError("Unknown plan", status_code=422)
    price_id = price_id_for_plan(plan)
    if not price_id:
        raise BillingError("Stripe price is not configured for this plan", status_code=503)
    _require_stripe_mode()
    if operations_customer_purchase and is_live_stripe_key(stripe_secret_key() or ""):
        raise BillingError("The $9.99 Operations Starter Plan is closed", status_code=403)

    # The isolated paid Starter rehearsal must never fall back to legacy
    # trial behavior or a live Stripe account.
    import os
    from app.core.nova.work_revenue.operations_acceptance import customer_sales_or_acceptance
    live_operations = is_live_stripe_key(stripe_secret_key() or "") and customer_sales_or_acceptance()
    if live_operations:
        catalog_plan = {"starter": "starter", "professional": "launch_99", "business": "business_299"}.get(plan)
        if price_id != LIVE_OPERATIONS_PRICES.get(catalog_plan) or nova_checkout_trial_enabled():
            raise BillingError("Paid Operations price or trial configuration is invalid", status_code=503)
    # The staging rehearsal flag must not close a production customer purchase.
    # It still rejects every non-production shape, including a production flag
    # flipped on by itself.
    production_sales = (
        os.getenv("APP_ENV") == "production"
        and os.getenv("AMICOR_ENVIRONMENT") == "production"
        and os.getenv("NOVA_STRIPE_LIVE_ENABLED") == "true"
        and customer_sales_or_acceptance()
        and not nova_checkout_trial_enabled()
        and is_live_stripe_key(stripe_secret_key() or "")
    )
    strict_starter = (
        os.getenv("NOVA_STARTER_SELF_SERVICE_STAGING_ENABLED") == "true"
        and not production_sales
    )
    if strict_starter:
        if (os.getenv("APP_ENV") != "staging"
                or os.getenv("AMICOR_ENVIRONMENT") != "staging"
                or os.getenv("NOVA_STRIPE_LIVE_ENABLED") != "false"
                or os.getenv("NOVA_OPERATIONS_CUSTOMER_SALES_ENABLED") != "false"
                or not str(stripe_secret_key() or "").startswith(("sk_test_", "rk_test_"))
                or plan != "starter"
                or not str(user.email or "").lower().endswith(".invalid")
                or nova_checkout_trial_enabled()
                or price_id != os.getenv("NOVA_STARTER_SELF_SERVICE_TEST_PRICE_ID", "").strip()):
            raise BillingError("Isolated paid Starter configuration required", status_code=503)

    row = _get_or_create_row(db, tenant)
    if strict_starter and (row.trial_used or row.trial_started_at
            or (row.stripe_checkout_session_id and (
                row.stripe_price_id != price_id
                or not row.stripe_checkout_session_id.startswith("cs_test_")))):
        raise BillingError("Existing checkout is incompatible with paid Starter rehearsal", status_code=409)
    if row.subscription_status in {STATUS_TRIALING, STATUS_ACTIVE} and row.stripe_subscription_id:
        raise BillingError("Tenant already has an active subscription", status_code=409)
    if (
        row.stripe_checkout_session_id
        and row.checkout_url
        and row.plan_key == plan
        and row.subscription_status == STATUS_INCOMPLETE
        and not row.stripe_subscription_id
    ):
        if live_operations and (row.stripe_price_id != price_id or not row.stripe_checkout_session_id.startswith("cs_live_") or row.trial_used):
            raise BillingError("Existing checkout is incompatible with paid Operations", status_code=409)
        db.commit()
        return {
            "checkout_url": row.checkout_url,
            "checkout_session_id": row.stripe_checkout_session_id,
            "plan": plan,
            "status": row.subscription_status,
            "trial_applied": bool(row.trial_used and row.trial_started_at),
        }

    client = get_nova_billing_stripe_client()
    if not row.stripe_customer_id:
        customer = client.create_customer(
            payload={
                "email": user.email,
                "metadata": {
                    "nova_product": "nova_saas",
                    "nova_tenant_id": tenant,
                    "nova_user_id": user.user_id,
                },
            },
            idempotency_key=f"nova-billing-customer:{tenant}",
        )
        customer_id = str(customer.get("id") or "").strip()
        if not customer_id:
            raise BillingError("Stripe customer could not be created", status_code=502)
        conflict = (
            db.query(NovaTenantSubscription)
            .filter(NovaTenantSubscription.stripe_customer_id == customer_id)
            .filter(NovaTenantSubscription.tenant_id != tenant)
            .first()
        )
        if conflict is not None:
            raise BillingError("Stripe customer already belongs to another tenant", status_code=409)
        row.stripe_customer_id = customer_id

    trial_days = nova_free_trial_days()
    apply_trial = nova_checkout_trial_enabled() and _trial_eligible(row)
    subscription_data: dict[str, Any] = {
        "metadata": {
            "nova_product": "nova_saas",
            "nova_tenant_id": tenant,
            "nova_plan_key": plan,
            "nova_user_id": user.user_id,
        }
    }
    if apply_trial:
        subscription_data["trial_period_days"] = trial_days

    session = client.create_checkout_session(
        payload={
            "mode": "subscription",
            "customer": row.stripe_customer_id,
            "client_reference_id": tenant,
            "success_url": public_success_url(),
            "cancel_url": public_cancel_url(),
            "line_items": [{"price": price_id, "quantity": 1}],
            "metadata": {
                "nova_product": "nova_saas",
                "nova_tenant_id": tenant,
                "nova_plan_key": plan,
                "nova_user_id": user.user_id,
            },
            "subscription_data": subscription_data,
        },
        idempotency_key=f"nova-billing-checkout:{tenant}:{plan}:{int(row.trial_used)}:{row.subscription_status}",
    )
    session_id = str(session.get("id") or "").strip()
    checkout_url = str(session.get("url") or "").strip()
    if not session_id or not checkout_url:
        raise BillingError("Stripe Checkout session could not be created", status_code=502)

    row.plan_key = plan
    row.stripe_price_id = price_id
    row.stripe_checkout_session_id = session_id
    row.checkout_url = checkout_url
    row.subscription_status = STATUS_INCOMPLETE
    if apply_trial:
        started = now()
        row.trial_used = True
        row.trial_started_at = started
        row.trial_ends_at = started + timedelta(days=trial_days)
    row.updated_at = now()
    db.commit()
    db.refresh(row)
    logger.info(
        "Nova billing checkout opened tenant_id=%s plan=%s trial_applied=%s",
        tenant,
        plan,
        apply_trial,
    )
    return {
        "checkout_url": checkout_url,
        "checkout_session_id": session_id,
        "plan": plan,
        "status": row.subscription_status,
        "trial_applied": apply_trial,
        "trial_ends_at": row.trial_ends_at.isoformat() if row.trial_ends_at else None,
    }


def start_portal(db: Session, *, user: UserContext, tenant_id: str | None = None) -> dict[str, Any]:
    ensure_nova_billing_schema()
    _require_billing_role(user)
    tenant = _tenant_id(user, tenant_id)
    _require_stripe_mode()
    row = (
        db.query(NovaTenantSubscription)
        .filter(NovaTenantSubscription.tenant_id == tenant)
        .first()
    )
    if row is None or not row.stripe_customer_id:
        raise BillingError("No Stripe customer exists for this tenant", status_code=404)
    client = get_nova_billing_stripe_client()
    session = client.create_billing_portal_session(
        payload={"customer": row.stripe_customer_id, "return_url": public_portal_return_url()},
        idempotency_key=f"nova-billing-portal:{tenant}:{row.stripe_customer_id}",
    )
    url = str(session.get("url") or "").strip()
    if not url:
        raise BillingError("Billing portal session could not be created", status_code=502)
    logger.info("Nova billing portal opened tenant_id=%s", tenant)
    return {"portal_url": url}


def subscription_status(db: Session, *, user: UserContext, tenant_id: str | None = None) -> dict[str, Any]:
    ensure_nova_billing_schema()
    _require_billing_role(user)
    tenant = _tenant_id(user, tenant_id)
    row = (
        db.query(NovaTenantSubscription)
        .filter(NovaTenantSubscription.tenant_id == tenant)
        .first()
    )
    if row is None:
        return {
            "plan": None,
            "status": None,
            "trial_ends_at": None,
            "current_period_end": None,
            "cancel_at_period_end": False,
            "has_access": nova_subscription_has_access(None),
            "enforcement": nova_subscription_enforcement_enabled(),
        }
    body = {
        "plan": row.plan_key,
        "status": row.subscription_status,
        "trial_ends_at": row.trial_ends_at.isoformat() if row.trial_ends_at else None,
        "current_period_end": row.current_period_end.isoformat() if row.current_period_end else None,
        "cancel_at_period_end": bool(row.cancel_at_period_end),
        "has_access": nova_subscription_has_access(row.subscription_status),
        "enforcement": nova_subscription_enforcement_enabled(),
    }
    serialized = json.dumps(body)
    if "sk_" in serialized or "whsec_" in serialized or "rk_" in serialized:
        raise BillingError("Subscription payload refused", status_code=500)
    return body


def verify_webhook(payload: bytes, signature: str | None) -> dict[str, Any]:
    secret = nova_billing_webhook_secret()
    if not secret:
        raise BillingError("Nova billing webhook secret is not configured", status_code=503)
    if not signature:
        raise BillingError("Missing Stripe-Signature header", status_code=400)
    import stripe

    try:
        stripe.Webhook.construct_event(payload, signature, secret)
    except Exception as exc:
        raise BillingError("Invalid webhook.", status_code=400) from exc
    parsed = json.loads(payload.decode("utf-8") if isinstance(payload, (bytes, bytearray)) else str(payload))
    if not isinstance(parsed, dict):
        raise BillingError("Invalid webhook payload", status_code=400)
    return parsed


def _event_object(event: dict[str, Any]) -> dict[str, Any]:
    data = event.get("data") if isinstance(event.get("data"), dict) else {}
    obj = data.get("object") if isinstance(data, dict) else None
    return obj if isinstance(obj, dict) else {}


def _record_revenue_event(
    db: Session,
    *,
    event_id: str,
    event_type: str,
    row: NovaTenantSubscription | None,
    obj: dict[str, Any],
) -> None:
    if event_type not in {"invoice.paid", "charge.refunded"}:
        return
    customer_id = obj.get("customer")
    if isinstance(customer_id, dict):
        customer_id = customer_id.get("id")
    subscription_id = obj.get("subscription")
    if isinstance(subscription_id, dict):
        subscription_id = subscription_id.get("id")
    invoice_id = obj.get("id") if event_type == "invoice.paid" else obj.get("invoice")
    if isinstance(invoice_id, dict):
        invoice_id = invoice_id.get("id")
    charge_id = obj.get("charge") or (obj.get("id") if event_type == "charge.refunded" else None)
    amount = obj.get("amount_paid") if event_type == "invoice.paid" else obj.get("amount_refunded")
    try:
        amount_cents = int(amount) if amount is not None else None
    except (TypeError, ValueError):
        amount_cents = None
    if event_type == "charge.refunded" and amount_cents is not None:
        amount_cents = -abs(amount_cents)
    db.add(
        NovaBillingRevenueEvent(
            stripe_event_id=event_id,
            event_type=event_type,
            tenant_id=row.tenant_id if row is not None else _tenant_from_obj(obj),
            stripe_customer_id=str(customer_id) if customer_id else None,
            stripe_subscription_id=str(subscription_id) if subscription_id else None,
            stripe_invoice_id=str(invoice_id) if invoice_id else None,
            stripe_charge_id=str(charge_id) if charge_id else None,
            amount_cents=amount_cents,
            currency=str(obj.get("currency") or "").lower() or None,
        )
    )


def _tenant_from_obj(obj: dict[str, Any]) -> str | None:
    metadata = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
    value = metadata.get("nova_tenant_id") or obj.get("client_reference_id")
    return str(value).strip() if value else None


def _row_for_event(db: Session, obj: dict[str, Any], event_type: str) -> NovaTenantSubscription | None:
    # Stripe signatures authenticate the sender, not a Nova tenant association.
    customer_id = obj.get("customer")
    if isinstance(customer_id, dict):
        customer_id = customer_id.get("id")
    if not customer_id:
        return None
    row = (
        db.query(NovaTenantSubscription)
        .filter(NovaTenantSubscription.stripe_customer_id == str(customer_id))
        .first()
    )
    if row is None:
        return None
    tenant_id = _tenant_from_obj(obj)
    if tenant_id and tenant_id != row.tenant_id:
        return None
    metadata = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
    plan = metadata.get("nova_plan_key")
    if plan and plan != row.plan_key:
        return None
    if event_type.startswith("customer.subscription."):
        # A subscription update must not silently change the agreed price or quantity.
        items = obj.get("items")
        if items is not None:
            data = items.get("data") if isinstance(items, dict) else None
            if not isinstance(data, list) or len(data) != 1 or items.get("has_more"):
                return None
            item = data[0]
            if not isinstance(item, dict):
                return None
            price = item.get("price")
            price_id = price.get("id") if isinstance(price, dict) else price
            if not row.stripe_price_id or price_id != row.stripe_price_id:
                return None
            if item.get("quantity", 1) != 1:
                return None
    if event_type == "checkout.session.completed":
        if obj.get("id") != row.stripe_checkout_session_id:
            return None
        if obj.get("mode") not in (None, "subscription"):
            return None
        # A completed subscription checkout must identify the subscription.
        checkout_subscription = obj.get("subscription")
        if isinstance(checkout_subscription, dict):
            checkout_subscription = checkout_subscription.get("id")
        if not isinstance(checkout_subscription, str) or not checkout_subscription.startswith("sub_"):
            return None
    subscription_id = obj.get("id") if event_type.startswith("customer.subscription.") else obj.get("subscription")
    if isinstance(subscription_id, dict):
        subscription_id = subscription_id.get("id")
    if row.stripe_subscription_id and subscription_id and str(subscription_id) != row.stripe_subscription_id:
        return None
    if event_type.startswith("customer.subscription.") or event_type.startswith("invoice."):
        if not row.stripe_subscription_id or subscription_id != row.stripe_subscription_id:
            return None
    return row


def _apply_subscription_object(row: NovaTenantSubscription, obj: dict[str, Any], *, deleted: bool = False) -> None:
    status = _map_status(str(obj.get("status") or ""), deleted=deleted)
    row.subscription_status = status
    sub_id = obj.get("id") if str(obj.get("object") or "") == "subscription" else obj.get("subscription")
    if isinstance(sub_id, dict):
        sub_id = sub_id.get("id")
    if sub_id and str(sub_id).startswith("sub_"):
        row.stripe_subscription_id = str(sub_id)
    customer_id = obj.get("customer")
    if isinstance(customer_id, dict):
        customer_id = customer_id.get("id")
    if customer_id:
        row.stripe_customer_id = str(customer_id)
    items = obj.get("items") if isinstance(obj.get("items"), dict) else {}
    data = items.get("data") if isinstance(items, dict) else None
    if data:
        first = data[0] if isinstance(data[0], dict) else {}
        price = first.get("price") if isinstance(first.get("price"), dict) else {}
        price_id = price.get("id") or first.get("price")
        if price_id:
            row.stripe_price_id = str(price_id)
    metadata = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
    plan = str(metadata.get("nova_plan_key") or row.plan_key or "").strip().lower()
    if plan:
        row.plan_key = plan
    row.cancel_at_period_end = bool(obj.get("cancel_at_period_end"))
    row.current_period_start = _dt(obj.get("current_period_start")) or row.current_period_start
    row.current_period_end = _dt(obj.get("current_period_end")) or row.current_period_end
    trial_start = _dt(obj.get("trial_start"))
    trial_end = _dt(obj.get("trial_end"))
    if trial_start:
        row.trial_used = True
        row.trial_started_at = row.trial_started_at or trial_start
    if trial_end:
        row.trial_ends_at = trial_end
    if status == STATUS_TRIALING:
        row.trial_used = True
    row.updated_at = now()


def process_webhook(db: Session, event: dict[str, Any]) -> dict[str, Any]:
    ensure_nova_billing_schema()
    event_id = str(event.get("id") or "").strip()
    event_type = str(event.get("type") or "")
    if not event_id:
        raise BillingError("Webhook event id is required", status_code=400)
    existing = (
        db.query(NovaBillingWebhookEvent)
        .filter(NovaBillingWebhookEvent.stripe_event_id == event_id)
        .first()
    )
    if existing is not None:
        logger.info("Nova billing webhook duplicate ignored event_id=%s type=%s", event_id, event_type)
        return {"duplicate": True, "result": "ignored"}

    obj = _event_object(event)
    row = _row_for_event(db, obj, event_type)
    result = "ignored"
    if row is None:
        result = "unmatched"
    elif event_type == "checkout.session.completed":
        customer_id = obj.get("customer")
        if isinstance(customer_id, dict):
            customer_id = customer_id.get("id")
        subscription_id = obj.get("subscription")
        if isinstance(subscription_id, dict):
            subscription_id = subscription_id.get("id")
        if customer_id:
            row.stripe_customer_id = str(customer_id)
        if subscription_id:
            row.stripe_subscription_id = str(subscription_id)
        metadata = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
        plan = str(metadata.get("nova_plan_key") or row.plan_key or "").strip().lower()
        if plan:
            row.plan_key = plan
        if row.trial_used and _aware(row.trial_ends_at) and _aware(row.trial_ends_at) > now():
            row.subscription_status = STATUS_TRIALING
        else:
            row.subscription_status = STATUS_ACTIVE if obj.get("payment_status") in {"paid", "no_payment_required"} else STATUS_INCOMPLETE
        row.updated_at = now()
        result = "checkout_completed"
    elif event_type in {"customer.subscription.created", "customer.subscription.updated"}:
        _apply_subscription_object(row, obj)
        result = "subscription_synced"
    elif event_type == "customer.subscription.deleted":
        _apply_subscription_object(row, obj, deleted=True)
        if row.current_period_end and _aware(row.current_period_end) <= now():
            row.subscription_status = STATUS_EXPIRED
        result = "subscription_deleted"
    elif event_type == "invoice.paid":
        # A later paid invoice must not restore a cancelled or expired subscription.
        revoked = row.subscription_status in {STATUS_CANCELLED, STATUS_EXPIRED}
        if not revoked and row.subscription_status != STATUS_TRIALING:
            row.subscription_status = STATUS_ACTIVE
        subscription_id = obj.get("subscription")
        if isinstance(subscription_id, dict):
            subscription_id = subscription_id.get("id")
        if subscription_id and not revoked:
            row.stripe_subscription_id = str(subscription_id)
        row.updated_at = now()
        result = "invoice_ignored_after_revocation" if revoked else "invoice_paid"
    elif event_type == "invoice.payment_failed":
        row.subscription_status = STATUS_PAST_DUE
        row.updated_at = now()
        result = "invoice_failed"
    elif event_type == "charge.refunded":
        result = "refund_recorded"

    if row is not None:
        _record_revenue_event(
            db,
            event_id=event_id,
            event_type=event_type,
            row=row,
            obj=obj,
        )

    db.add(
        NovaBillingWebhookEvent(
            stripe_event_id=event_id,
            event_type=event_type or "unknown",
            tenant_id=row.tenant_id if row is not None else _tenant_from_obj(obj),
            processing_result=result,
        )
    )
    db.commit()
    logger.info(
        "Nova billing webhook processed event_type=%s result=%s tenant_id=%s",
        event_type,
        result,
        row.tenant_id if row is not None else None,
    )
    return {"duplicate": False, "result": result}


def safe_error_detail(exc: Exception) -> str:
    return sanitize_stripe_error(str(exc))
