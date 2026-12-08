"""Production payment checks for VoiceLedger's Minnesota downloadable licenses.

The staging HTTP service does not import this module. A production worker must
provide trusted Stripe responses and an order read from its own durable store.
"""
from dataclasses import dataclass
from datetime import datetime
import re
from zoneinfo import ZoneInfo

from flow import REGISTRATION_EFFECTIVE, validate_webhook
from sandbox_policy import BASE_CENTS, SKU, require, validate_session_details


@dataclass(frozen=True)
class LiveVariant:
    product: str
    price: str
    tax_code: str


CATALOG = {
    "personal": LiveVariant(
        "prod_AmicorVoiceLedgerPersonal", "price_1UkFGbBCDlIbm4gmCUly8mmN", "txcd_10202000"
    ),
    "business": LiveVariant(
        "prod_AmicorVoiceLedgerBusiness", "price_1UkFH5BCDlIbm4gm3PyVxOSQ", "txcd_10202003"
    ),
}
MINNESOTA = ZoneInfo("America/Chicago")


def verify_release(now, registration, *, enabled):
    """Fail closed before a new checkout or a new capture."""
    require(enabled is True, "Live checkout is closed")
    require(now.utcoffset() is not None, "A timezone-aware release timestamp is required")
    require(now.astimezone(MINNESOTA).date() >= REGISTRATION_EFFECTIVE,
            "Minnesota registration effective date has not arrived")
    stamp = now.timestamp()
    jurisdiction = (registration.get("country_options") or {}).get("us") or {}
    starts, ends = registration.get("active_from"), registration.get("expires_at")
    require(registration.get("livemode") is True and registration.get("status") == "active"
            and registration.get("country") == "US" and jurisdiction.get("state") == "MN"
            and jurisdiction.get("type") == "state_sales_tax"
            and type(starts) is int and starts <= stamp
            and (ends is None or (type(ends) is int and ends > stamp)),
            "An active live Minnesota Stripe Tax registration is required")


def verify_catalog(use, price, product):
    require(use in CATALOG, "Unknown license type")
    entry = CATALOG[use]
    require(product.get("id") == entry.product and product.get("tax_code") == entry.tax_code
            and product.get("livemode") is True and product.get("active") is True,
            "The approved live product and tax classification must be active")
    require(price.get("id") == entry.price and price.get("product") == entry.product
            and price.get("livemode") is True and price.get("active") is True
            and price.get("unit_amount") == BASE_CENTS and price.get("currency") == "usd"
            and price.get("tax_behavior") == "exclusive" and price.get("type") == "one_time",
            "The approved live one-time price must be active")
    return entry


def checkout_fields(order, *, price, product, registration, enabled, now: datetime):
    verify_release(now, registration, enabled=enabled)
    use = order["customer_use"]
    entry = verify_catalog(use, price, product)
    ref = order["order_id"]
    require(bool(re.fullmatch(r"[0-9a-f]{32}", ref)), "Invalid order reference")
    return {
        "mode": "payment",
        "payment_method_types[0]": "card",
        "payment_intent_data[capture_method]": "manual",
        "payment_intent_data[metadata][sku]": SKU,
        "payment_intent_data[metadata][order_id]": ref,
        "payment_intent_data[metadata][customer_use]": use,
        "line_items[0][price]": entry.price,
        "line_items[0][quantity]": "1",
        "billing_address_collection": "required",
        "automatic_tax[enabled]": "true",
        "adaptive_pricing[enabled]": "false",
        "customer_email": order["email"],
        "client_reference_id": ref,
        "metadata[sku]": SKU,
        "metadata[order_id]": ref,
        "metadata[customer_use]": use,
    }


def verify_intent(session, order):
    """Check expanded, server-retrieved Checkout and PaymentIntent objects."""
    sid = order["session_id"]
    require(bool(re.fullmatch(r"cs_live_[A-Za-z0-9_]+", sid)), "Live session required")
    use = order["customer_use"]
    require(use in CATALOG, "Unknown license type")
    totals = validate_session_details(
        session, catalog=CATALOG[use], livemode=True, use=use, order_id=order["order_id"],
        email=order["email"], session_id=sid,
    )
    intent = session.get("payment_intent")
    require(isinstance(intent, dict), "Expanded PaymentIntent required")
    metadata = intent.get("metadata") or {}
    require(bool(re.fullmatch(r"pi_[A-Za-z0-9]+", str(intent.get("id", ""))))
            and intent.get("livemode") is True and intent.get("currency") == "usd"
            and intent.get("capture_method") == "manual" and intent.get("amount") == totals["total"]
            and metadata.get("sku") == SKU and metadata.get("order_id") == order["order_id"]
            and metadata.get("customer_use") == use, "PaymentIntent does not match the order")
    return intent, totals


def capture_parameters(session, order, *, now, registration, enabled):
    verify_release(now, registration, enabled=enabled)
    intent, totals = verify_intent(session, order)
    require(session.get("payment_status") in ("unpaid", "paid"), "Invalid authorization status")
    require(intent.get("status") == "requires_capture" and intent.get("amount_received") == 0
            and intent.get("amount_capturable") == totals["total"], "No matching card authorization")
    return intent["id"], {"amount_to_capture": totals["total"]}


def verify_fulfillment(session, order):
    intent, totals = verify_intent(session, order)
    charge = intent.get("latest_charge")
    require(session.get("payment_status") == "paid" and intent.get("status") == "succeeded"
            and intent.get("amount_received") == totals["total"] and isinstance(charge, dict),
            "Payment capture has not been verified")
    require(charge.get("livemode") is True and charge.get("payment_intent") == intent["id"]
            and bool(re.fullmatch(r"ch_[A-Za-z0-9]+", str(charge.get("id", ""))))
            and charge.get("status") == "succeeded" and charge.get("paid") is True
            and charge.get("currency") == "usd" and charge.get("amount") == totals["total"]
            and charge.get("captured") is True and charge.get("amount_captured") == totals["total"]
            and charge.get("refunded") is False and charge.get("amount_refunded") == 0
            and charge.get("disputed") is False, "Charge is reversed or capture does not match")
    return totals


def read_live_event(raw, signature, secret, *, now=None):
    require(isinstance(secret, str) and secret.startswith("whsec_") and len(secret) >= 12,
            "Dedicated live Stripe webhook signing secret required")
    return validate_webhook(raw, signature, secret, now=now, expected_livemode=True)
