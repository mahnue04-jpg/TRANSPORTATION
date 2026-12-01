"""Verify Launch/Business subscription checkout evidence after signature check.

Does not verify signatures, charge money, or fulfill tasks. Only the Operations
Agent webhook may apply returned updates.
"""
from __future__ import annotations

from app.core.nova.billing.operations_catalog import LIVE_OPERATIONS_PRICES
from app.modules.marketing.operations_billing import AGENT_PLANS, subscription_test_price

SUBSCRIPTION_PLANS = frozenset({"launch_99", "business_299"})


def _price_id_from_session(obj: dict) -> str | None:
    items = obj.get("line_items")
    if isinstance(items, dict):
        items = items.get("data")
    if not isinstance(items, list) or len(items) != 1:
        return None
    item = items[0]
    if not isinstance(item, dict) or item.get("quantity") not in (1, None):
        return None
    price = item.get("price")
    if isinstance(price, dict):
        price = price.get("id")
    return str(price) if isinstance(price, str) and price.startswith("price_") else None


def subscription_checkout_outcome(
    lead, event_type: str, obj: dict, metadata: dict, *, expected_livemode: bool,
) -> str:
    """Return paid/pending/failed/expired or ignore for monthly Operations plans."""
    plan = str(getattr(lead, "service_plan", "") or "")
    if plan not in SUBSCRIPTION_PLANS or not event_type.startswith(("checkout.session.", "invoice.")):
        return "ignored"
    if (
        not lead.stripe_checkout_session_id
        or str(obj.get("customer") or "") != str(lead.stripe_customer_id or "")
        or str(metadata.get("nova_agent_plan") or plan) != plan
        or obj.get("livemode") is not expected_livemode
    ):
        return "checkout_identity_mismatch"

    expected_amount = int(AGENT_PLANS[plan]["amount_cents"])
    expected_price = (
        LIVE_OPERATIONS_PRICES[plan] if expected_livemode
        else subscription_test_price(plan)
    )
    if not expected_price:
        return "subscription_price_unconfigured"

    if event_type in {"checkout.session.completed", "checkout.session.async_payment_succeeded"}:
        if str(obj.get("id") or "") != lead.stripe_checkout_session_id:
            return "checkout_identity_mismatch"
        if obj.get("mode") != "subscription" or obj.get("currency") != "usd":
            return "subscription_checkout_mismatch"
        # Always require the exact package amount. Missing/zero totals must not
        # mark Launch/Business paid when line_items are unexpanded.
        amount = obj.get("amount_total")
        if type(amount) is not int or amount != expected_amount:
            return "subscription_payment_amount_mismatch"
        price_id = _price_id_from_session(obj)
        if price_id is not None and price_id != expected_price:
            return "subscription_price_mismatch"
        if obj.get("payment_status") == "paid":
            return "paid"
        return "already_paid" if lead.payment_status == "paid" else "pending"

    if event_type == "invoice.paid":
        if obj.get("currency") != "usd" or obj.get("status") != "paid":
            return "subscription_invoice_mismatch"
        amount_paid = obj.get("amount_paid")
        if type(amount_paid) is not int or amount_paid != expected_amount:
            return "subscription_payment_amount_mismatch"
        return "paid"

    if event_type in {"checkout.session.async_payment_failed", "invoice.payment_failed"}:
        return "already_paid" if lead.payment_status == "paid" else "failed"
    if event_type == "checkout.session.expired":
        return "already_paid" if lead.payment_status == "paid" else "expired"
    return "ignored"


def subscription_id_from_object(obj: dict) -> str | None:
    subscription = obj.get("subscription")
    if isinstance(subscription, dict):
        subscription = subscription.get("id")
    if isinstance(subscription, str) and subscription.startswith("sub_"):
        return subscription
    parent = obj.get("parent")
    if isinstance(parent, dict) and parent.get("type") == "subscription_details":
        details = parent.get("subscription_details") or {}
        subscription = details.get("subscription")
        if isinstance(subscription, dict):
            subscription = subscription.get("id")
        if isinstance(subscription, str) and subscription.startswith("sub_"):
            return subscription
    return None


def _stripe_id(value, prefix: str) -> str | None:
    if isinstance(value, dict):
        value = value.get("id")
    return value if isinstance(value, str) and value.startswith(prefix) else None


def renewal_invoice_binding(obj: dict) -> tuple[str, str] | None:
    """Resolve a regular renewal to a Stripe subscription and customer."""
    if (obj.get("object") != "invoice" or obj.get("billing_reason") != "subscription_cycle"
            or obj.get("status") != "paid" or obj.get("currency") != "usd"
            or obj.get("paid_out_of_band") is True or not _stripe_id(obj.get("id"), "in_")):
        return None
    parent = obj.get("parent")
    details = parent.get("subscription_details") if isinstance(parent, dict) else None
    if isinstance(parent, dict) and (parent.get("type") != "subscription_details"
                                    or not isinstance(details, dict)):
        return None
    modern = _stripe_id(details.get("subscription"), "sub_") if isinstance(details, dict) else None
    legacy = _stripe_id(obj.get("subscription"), "sub_")
    if isinstance(details, dict) and (not modern or legacy and modern != legacy):
        return None
    subscription = modern or legacy
    customer = _stripe_id(obj.get("customer"), "cus_")
    return (subscription, customer) if subscription and customer else None


def renewal_invoice_matches(plan: str, obj: dict, *, expected_livemode: bool) -> bool:
    """Accept one unprorated, full-price monthly line on an already bound order."""
    binding = renewal_invoice_binding(obj)
    if plan not in SUBSCRIPTION_PLANS or not binding or obj.get("livemode") is not expected_livemode:
        return False
    price = LIVE_OPERATIONS_PRICES[plan] if expected_livemode else subscription_test_price(plan)
    amount = AGENT_PLANS[plan]["amount_cents"]
    if not price or type(obj.get("amount_paid")) is not int or obj["amount_paid"] != amount:
        return False
    lines = obj.get("lines")
    if not isinstance(lines, dict) or lines.get("has_more") is not False:
        return False
    rows = lines.get("data")
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        return False
    line = rows[0]
    if (type(line.get("quantity")) is not int or line["quantity"] != 1
            or line.get("currency") != "usd" or type(line.get("amount")) is not int
            or line["amount"] != amount):
        return False
    if "parent" in line or "pricing" in line:
        parent, pricing = line.get("parent"), line.get("pricing")
        if not isinstance(parent, dict) or parent.get("type") != "subscription_item_details":
            return False
        if not isinstance(pricing, dict) or pricing.get("type") != "price_details":
            return False
        details, price_details = parent.get("subscription_item_details"), pricing.get("price_details")
        return (
            isinstance(details, dict) and isinstance(price_details, dict)
            and _stripe_id(details.get("subscription"), "sub_") == binding[0]
            and details.get("proration") is False
            and _stripe_id(price_details.get("price"), "price_") == price
        )
    return (
        line.get("type") == "subscription"
        and _stripe_id(line.get("subscription"), "sub_") == binding[0]
        and line.get("proration") is False
        and _stripe_id(line.get("price"), "price_") == price
    )
