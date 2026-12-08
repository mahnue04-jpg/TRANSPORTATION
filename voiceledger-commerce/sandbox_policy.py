"""Isolated sandbox checkout policy. Not a route or fulfillment service."""
from dataclasses import dataclass

SKU = "voiceledger_pro"
BASE_CENTS = 3900

@dataclass(frozen=True)
class Variant:
    product: str
    price: str

VARIANTS = {
    "business": Variant("prod_VkF78Rhw7QDE9l", "price_1Uikd8BCDlIbm4gm1HK9cJLZ"),
    "personal": Variant("prod_VkF79OG23dEmfX", "price_1UikdABCDlIbm4gm2zrMl9ol"),
}

class PolicyError(ValueError):
    pass

def require(condition, message):
    if not condition:
        raise PolicyError(message)

def variant(use):
    require(isinstance(use, str) and use in VARIANTS, "Unknown customer use")
    return VARIANTS[use]

def is_test_stripe_secret(secret_key: str) -> bool:
    """Accept Stripe TEST secret or restricted keys only. Never live keys."""
    if not isinstance(secret_key, str) or len(secret_key) < 12:
        return False
    if secret_key.startswith(("sk_live_", "rk_live_")):
        return False
    return secret_key.startswith(("sk_test_", "rk_test_"))


def checkout_fields(use, order_id, secret_key):
    require(is_test_stripe_secret(secret_key), "TEST key required")
    require(isinstance(order_id, str) and bool(order_id.strip()), "Order required")
    v = variant(use)
    return {
        "mode": "payment",
        "line_items[0][price]": v.price,
        "line_items[0][quantity]": "1",
        "automatic_tax[enabled]": "true",
        "billing_address_collection": "required",
        "client_reference_id": order_id,
        "metadata[sku]": SKU,
        "metadata[order_id]": order_id,
        "metadata[customer_use]": use,
    }

def validate_paid(session, *, use, order_id, email, session_id, allow_zero_tax=False):
    """Validate a server-retrieved session against a trusted persisted order.
    
    Caller must verify webhook signature and independently authorize any
    zero-tax exception. No entitlement is created here.
    """
    require(isinstance(session_id, str) and session_id.startswith("cs_test_"),
            "TEST session required")
    require(session.get("payment_status") == "paid", "Unpaid session")
    return validate_session_details(
        session, catalog=variant(use), livemode=False, use=use, order_id=order_id,
        email=email, session_id=session_id, allow_zero_tax=allow_zero_tax,
    )


def validate_session_details(session, *, catalog, livemode, use, order_id, email,
                             session_id, allow_zero_tax=False):
    """Validate immutable checkout details for the expected order and Stripe mode."""
    require(session.get("id") == session_id and session.get("livemode") is livemode,
            "Wrong session or mode")
    require(session.get("mode") == "payment" and session.get("status") == "complete",
            "Incomplete Checkout Session")
    require(session.get("currency") == "usd", "Wrong currency")
    require(session.get("client_reference_id") == order_id, "Wrong order")
    meta = session.get("metadata") or {}
    require(meta.get("sku") == SKU and meta.get("order_id") == order_id
            and meta.get("customer_use") == use, "Wrong product or order metadata")
    customer = session.get("customer_details") or {}
    actual = customer.get("email")
    require(isinstance(actual, str) and isinstance(email, str) and bool(email.strip())
            and actual.strip().lower() == email.strip().lower(), "Wrong customer")
    address = customer.get("address") or {}
    require(address.get("country") == "US" and address.get("state") == "MN"
            and bool(address.get("postal_code")), "Minnesota billing address required")
    automatic = session.get("automatic_tax") or {}
    require(automatic.get("enabled") is True and automatic.get("status") == "complete",
            "Tax calculation incomplete")
    listing = session.get("line_items") or {}
    items = listing.get("data") or []
    require(listing.get("has_more") is False and len(items) == 1
            and type(items[0].get("quantity")) is int and items[0]["quantity"] == 1,
            "Expected one license")
    item = items[0]
    price = item.get("price") or {}
    require(price.get("id") == catalog.price and price.get("product") == catalog.product
            and price.get("livemode") is livemode and price.get("currency") == "usd"
            and price.get("type") == "one_time" and price.get("tax_behavior") == "exclusive"
            and price.get("unit_amount") == BASE_CENTS, "Wrong price")
    details = session.get("total_details") or {}
    tax = details.get("amount_tax")
    require(type(tax) is int and tax >= 0 and (tax > 0 or allow_zero_tax is True),
            "Tax absent or unauthorized zero tax")
    require(details.get("amount_discount") == 0 and details.get("amount_shipping") == 0,
            "Unexpected discount or shipping")
    require(session.get("amount_subtotal") == BASE_CENTS
            and session.get("amount_total") == BASE_CENTS + tax
            and item.get("amount_subtotal") == BASE_CENTS
            and item.get("amount_tax") == tax
            and item.get("amount_total") == BASE_CENTS + tax,
            "Payment totals inconsistent")
    return {"sku": SKU, "customer_use": use, "subtotal": BASE_CENTS, "tax": tax,
            "total": BASE_CENTS + tax}
