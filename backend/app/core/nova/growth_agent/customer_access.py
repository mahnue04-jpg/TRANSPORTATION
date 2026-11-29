"""Supervised Growth package access. No charge and no live entitlement."""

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
    entitled = status == "active" and (subscription or {}).get("charge") is False and (subscription or {}).get("paid") is False
    if entitled:
        reason = "awaiting_price_approval"
    elif status == "canceled":
        reason = "subscription_canceled"
    elif status == "prepared":
        reason = "checkout_prepared"
    else:
        reason = "subscription_not_active"
    return {
        "organization_id": organization_id,
        "package": SUPERVISED_PACKAGE,
        "entitled": entitled,
        "paid": False,
        "entitlement_reason": reason,
        "subscription_status": status or None,
        "proposed_monthly_price_usd": 79,
        "pricing_status": "pending_owner_approval",
        "stripe_price_id": None,
        "sales_enabled": growth_sales_enabled(),
        "charge": False,
        "external_messaging": False,
    }


def prepare_supervised_checkout() -> dict:
    """Describe checkout. Stripe is not called and no price is created."""
    from app.core.nova.growth_agent.supervised_billing import checkout_payload, submit_checkout

    submitted = submit_checkout(checkout_payload(organization_id="pending"))
    return {
        "status": "prepared",
        "package": SUPERVISED_PACKAGE,
        "charge": False,
        "paid": False,
        "stripe_called": submitted["stripe_called"],
        "sales_enabled": growth_sales_enabled(),
        "amount_cents": 7900,
        "proposed_monthly_price_usd": 79,
        "pricing_status": "pending_owner_approval",
        "stripe_price_id": None,
        "url": None,
        "detail": "Proposed $79/month is waiting for owner pricing approval",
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
