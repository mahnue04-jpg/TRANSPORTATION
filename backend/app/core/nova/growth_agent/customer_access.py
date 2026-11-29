"""Supervised Growth package access. Public sales stay closed."""

from __future__ import annotations

import os

from app.core.nova.growth_agent.errors import CrossTenantError, TenantRequiredError

SUPERVISED_PACKAGE = "supervised_intake"


def growth_sales_enabled() -> bool:
    """Public Growth sales stay closed unless an owner sets this exact flag later."""
    return os.getenv("NOVA_GROWTH_CUSTOMER_SALES_ENABLED") == "true"


def customer_workspace(
    user_organization_id: str | None,
    requested_organization_id: str | None = None,
    subscription: dict | None = None,
) -> dict:
    """Return one customer's package without opening another tenant or charging."""
    organization_id = str(user_organization_id or "").strip()
    if not organization_id or organization_id == "global":
        raise TenantRequiredError("Growth workspace requires the signed-in organization")
    requested = str(requested_organization_id or "").strip()
    if requested and requested != organization_id:
        raise CrossTenantError("Growth workspace is limited to the signed-in organization")
    status = str((subscription or {}).get("status") or "")
    livemode = (subscription or {}).get("livemode") is True
    price = (subscription or {}).get("stripe_price_id")
    paid = (subscription or {}).get("paid") is True
    if livemode and price != "price_1UhF8rBCDlIbm4gm9w6RN9JJ":
        paid = False
    entitled = status == "active" and paid
    if entitled:
        reason = "subscription_active"
    elif status == "refunded":
        reason = "subscription_refunded"
    elif status == "payment_failed":
        reason = "payment_failed"
    elif status == "canceled":
        reason = "subscription_canceled"
    elif status in {"prepared", "open"}:
        reason = "checkout_prepared"
    else:
        reason = "subscription_not_active"
    return {
        "organization_id": organization_id,
        "package": SUPERVISED_PACKAGE,
        "entitled": entitled,
        "paid": paid,
        "entitlement_reason": reason,
        "subscription_status": status or None,
        "proposed_monthly_price_usd": 79,
        "monthly_price_usd": 79,
        "pricing_status": "approved_live" if livemode and paid else "approved_test",
        "trial_days": 0,
        "stripe_price_id": price if livemode and paid else None,
        "sales_enabled": growth_sales_enabled(),
        "charge": False,
        "external_messaging": False,
    }


def prepare_supervised_checkout() -> dict:
    """Describe the approved test checkout. Public sales stay closed."""
    from app.core.nova.growth_agent.supervised_billing import test_checkout_allowed

    return {
        "status": "prepared",
        "package": SUPERVISED_PACKAGE,
        "charge": False,
        "paid": False,
        "stripe_called": test_checkout_allowed(),
        "sales_enabled": growth_sales_enabled(),
        "amount_cents": 7900,
        "proposed_monthly_price_usd": 79,
        "monthly_price_usd": 79,
        "trial_days": 0,
        "pricing_status": "approved_test",
        "stripe_price_id": None,
        "url": None,
        "detail": "Approved $79/month test subscription. Public sales remain closed.",
    }


def inquiry_handoff_allowed(
    *,
    consent: bool,
    is_synthetic: bool,
    synthetic_enabled: bool,
    customer_enabled: bool,
) -> bool:
    """Owner approval requires the matching source flag and recorded consent."""
    if consent is not True:
        return False
    return synthetic_enabled if is_synthetic else customer_enabled
