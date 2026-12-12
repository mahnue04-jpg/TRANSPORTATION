"""Read-only Stripe snapshot aggregation with TEST/live separation.

Uses restricted keys only. Never certifies verified revenue, never writes,
and never mixes livemode. Unknown counts stay unknown (not coerced to zero).
"""
from __future__ import annotations

import json
import re
from urllib.request import ProxyHandler, Request, build_opener

from .commerce_growth_stripe_read import MAX_BYTES, NoRedirect, _charge_id, observe_charge

SUB_RE = re.compile(r"^sub_[A-Za-z0-9_]{1,125}$")
REFUND_RE = re.compile(r"^re_[A-Za-z0-9_]{1,125}$")
CUST_RE = re.compile(r"^cus_[A-Za-z0-9_]{1,125}$")
KEY_RE = re.compile(r"^rk_(live|test)_[A-Za-z0-9_]{1,512}$")


def _get(key, resource, identifier):
    prefixes = {"charges": "ch_", "subscriptions": "sub_", "refunds": "re_", "customers": "cus_"}
    if resource not in prefixes or not isinstance(identifier, str) or not identifier.startswith(prefixes[resource]):
        raise ValueError("Invalid resource")
    url = "https://api.stripe.com/v1/" + resource + "/" + identifier
    request = Request(
        url,
        headers={
            "Authorization": "Bearer " + key,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        },
        method="GET",
    )
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=10) as response:
        if (response.geturl() != url or response.status != 200 or
                response.headers.get_content_type() != "application/json" or
                response.headers.get("Content-Encoding", "identity").lower() != "identity"):
            raise ValueError("Unexpected response")
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Response too large")
        return json.loads(raw)


def _unique(values, pattern=None, charge=False):
    seen = []
    dupes = 0
    for value in values or ():
        if charge:
            ok = _charge_id(value)
        else:
            ok = isinstance(value, str) and pattern.fullmatch(value) is not None
        if not ok:
            continue
        if value in seen:
            dupes += 1
            continue
        seen.append(value)
    return seen, dupes


def build_stripe_snapshot(
    *,
    key="",
    expected_livemode=False,
    allow_live_read=False,
    enabled=False,
    charge_ids=(),
    subscription_ids=(),
    refund_ids=(),
    customer_ids=(),
    fetcher=None,
):
    base = {
        "schema_version": 1,
        "department": "central_intelligence",
        "payment_writes_authorized": False,
        "mock_metrics_as_live": False,
        "verified_revenue_cents": None,
        "payment_verification_performed": False,
        "provider_authentication_performed": False,
        "orders_count": None,
        "orders_unknown": True,
        "subscriptions_count": None,
        "subscriptions_unknown": True,
        "refunds_count": None,
        "refunds_unknown": True,
        "customers_count": None,
        "customers_unknown": True,
        "gross_cents": None,
        "refunded_cents": None,
        "duplicate_ids_suppressed": 0,
        "mode": "unconfigured",
    }
    if enabled is not True:
        return {**base, "status": "DISABLED"}
    if type(expected_livemode) is not bool:
        return {**base, "status": "CONFIGURATION_REQUIRED"}
    if not isinstance(key, str) or KEY_RE.fullmatch(key) is None:
        return {**base, "status": "CONFIGURATION_REQUIRED"}
    if key.startswith("rk_live_") != expected_livemode:
        return {**base, "status": "CONFIGURATION_REQUIRED"}
    if expected_livemode and allow_live_read is not True:
        return {**base, "status": "CONFIGURATION_REQUIRED", "mode": "live"}

    charges, d1 = _unique(charge_ids, charge=True)
    subscriptions, d2 = _unique(subscription_ids, SUB_RE)
    refunds, d3 = _unique(refund_ids, REFUND_RE)
    customers, d4 = _unique(customer_ids, CUST_RE)
    dupes = d1 + d2 + d3 + d4

    if not (charges or subscriptions or refunds or customers):
        return {
            **base,
            "status": "ZERO",
            "mode": "live" if expected_livemode else "test",
            "orders_count": 0,
            "orders_unknown": False,
            "subscriptions_count": 0,
            "subscriptions_unknown": False,
            "refunds_count": 0,
            "refunds_unknown": False,
            "customers_count": 0,
            "customers_unknown": False,
            "gross_cents": 0,
            "refunded_cents": 0,
            "duplicate_ids_suppressed": dupes,
        }

    get = fetcher or _get
    observed_orders = 0
    gross = 0
    refunded = 0
    provider_auth = fetcher is None
    try:
        charge_fetcher = None
        if fetcher is not None:
            def charge_fetcher(fetch_key, charge_id, _get=get):
                return _get(fetch_key, "charges", charge_id)
        for charge_id in charges:
            observation = observe_charge(
                charge_id=charge_id, key=key, enabled=True,
                expected_livemode=expected_livemode, allow_live_read=allow_live_read,
                fetcher=charge_fetcher,
            )
            if observation.get("status") != "OBSERVED":
                continue
            if observation.get("livemode") is not expected_livemode:
                continue
            observed_orders += 1
            amount = observation.get("amount_cents")
            refunded_cents = observation.get("refunded_cents")
            if type(amount) is int:
                gross += amount
            if type(refunded_cents) is int:
                refunded += refunded_cents
            provider_auth = provider_auth or observation.get("provider_authentication_performed") is True

        sub_ok = 0
        for sub_id in subscriptions:
            row = get(key, "subscriptions", sub_id)
            if (isinstance(row, dict) and row.get("object") == "subscription" and
                    row.get("id") == sub_id and row.get("livemode") is expected_livemode):
                sub_ok += 1

        refund_ok = 0
        for refund_id in refunds:
            row = get(key, "refunds", refund_id)
            if (isinstance(row, dict) and row.get("object") == "refund" and
                    row.get("id") == refund_id and row.get("livemode") is expected_livemode):
                refund_ok += 1
                amount = row.get("amount")
                if type(amount) is int and 0 <= amount <= 10**9:
                    # Prefer explicit refund objects when provided; charge refunded_cents already counted once.
                    pass

        cust_ok = 0
        for customer_id in customers:
            row = get(key, "customers", customer_id)
            if (isinstance(row, dict) and row.get("object") == "customer" and
                    row.get("id") == customer_id and row.get("livemode") is expected_livemode):
                cust_ok += 1
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        return {**base, "status": "FETCH_OR_PARSE_FAILED", "mode": "live" if expected_livemode else "test",
                "duplicate_ids_suppressed": dupes}

    return {
        **base,
        "status": "OBSERVED",
        "mode": "live" if expected_livemode else "test",
        "orders_count": observed_orders if charges else None,
        "orders_unknown": not bool(charges),
        "subscriptions_count": sub_ok if subscriptions else None,
        "subscriptions_unknown": not bool(subscriptions),
        "refunds_count": refund_ok if refunds else (0 if charges else None),
        "refunds_unknown": not bool(refunds) and not bool(charges),
        "customers_count": cust_ok if customers else None,
        "customers_unknown": not bool(customers),
        "gross_cents": gross if charges else None,
        "refunded_cents": refunded if charges else None,
        "provider_authentication_performed": provider_auth and fetcher is None,
        "duplicate_ids_suppressed": dupes,
    }
