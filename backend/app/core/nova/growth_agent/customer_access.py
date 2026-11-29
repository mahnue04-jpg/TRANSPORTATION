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
) -> dict:
    """Return one customer's prepared package without opening another tenant."""
    organization_id = str(user_organization_id or "").strip()
    if not organization_id or organization_id == "global":
        raise TenantRequiredError("Growth workspace requires the signed-in organization")
    requested = str(requested_organization_id or "").strip()
    if requested and requested != organization_id:
        raise CrossTenantError("Growth workspace is limited to the signed-in organization")
    return {
        "organization_id": organization_id,
        "package": SUPERVISED_PACKAGE,
        "entitled": False,
        "entitlement_reason": "subscription_not_active",
        "sales_enabled": growth_sales_enabled(),
        "charge": False,
        "external_messaging": False,
    }


def prepare_supervised_checkout() -> dict:
    """Describe the future checkout. This release never calls Stripe."""
    return {
        "status": "disabled",
        "package": SUPERVISED_PACKAGE,
        "charge": False,
        "stripe_called": False,
        "sales_enabled": growth_sales_enabled(),
        "detail": "Growth sales are disabled",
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
