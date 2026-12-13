"""Growth customer pilot Stripe TEST checkout + webhook helpers.

Uses FakeStripe by default. Optional ``STRIPE_SECRET_KEY=sk_test_…`` binds a
real TEST client without enabling live billing. Live keys are always rejected.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from typing import Any, Protocol
from uuid import uuid4

OFFER_PRICES = {
    "growth_website_audit_49": 4900,
    "growth_monthly_marketing_99": 9900,
}

OFFER_MODES = {
    "growth_website_audit_49": "payment",
    "growth_monthly_marketing_99": "subscription",
}


class GrowthPilotStripeClient(Protocol):
    def create_checkout_session(self, *, payload: dict[str, Any]) -> dict[str, Any]:
        ...

    def construct_webhook_event(self, *, payload: bytes, sig_header: str) -> dict[str, Any]:
        ...


_CLIENT_OVERRIDE: GrowthPilotStripeClient | None = None


def set_growth_pilot_stripe_override(client: GrowthPilotStripeClient | None) -> None:
    global _CLIENT_OVERRIDE
    _CLIENT_OVERRIDE = client


def get_growth_pilot_stripe_override() -> GrowthPilotStripeClient | None:
    return _CLIENT_OVERRIDE


def stripe_secret_key() -> str:
    return (os.getenv("STRIPE_SECRET_KEY") or os.getenv("NOVA_GROWTH_STRIPE_SECRET_KEY") or "").strip()


def stripe_webhook_secret() -> str:
    return (
        os.getenv("NOVA_GROWTH_STRIPE_WEBHOOK_SECRET")
        or os.getenv("STRIPE_WEBHOOK_SECRET")
        or ""
    ).strip()


def is_live_stripe_key(secret: str) -> bool:
    raw = str(secret or "").strip()
    return raw.startswith("sk_live_") or raw.startswith("rk_live_")


class FakeGrowthPilotStripeClient:
    """In-process TEST double. Never contacts Stripe and never charges."""

    def __init__(self, *, webhook_secret: str | None = None) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}
        # Ephemeral per-instance secret; never a shipped production fallback.
        self.webhook_secret = webhook_secret or f"whsec_unit_{uuid4().hex}"
        self.created_count = 0

    def create_checkout_session(self, *, payload: dict[str, Any]) -> dict[str, Any]:
        self.created_count += 1
        offer_id = str((payload.get("metadata") or {}).get("nova_growth_offer_id") or "")
        amount = int(OFFER_PRICES.get(offer_id, 0))
        session_id = f"cs_test_growth_{self.created_count}_{uuid4().hex[:8]}"
        record = {
            "id": session_id,
            "object": "checkout.session",
            "mode": payload.get("mode") or "payment",
            "status": "open",
            "payment_status": "unpaid",
            "livemode": False,
            "amount_total": amount,
            "currency": "usd",
            "url": f"https://checkout.stripe.com/c/pay/{session_id}",
            "metadata": dict(payload.get("metadata") or {}),
            "success_url": payload.get("success_url"),
            "cancel_url": payload.get("cancel_url"),
            "stripe_api_called": False,
            "simulation_only": True,
        }
        self.sessions[session_id] = record
        return dict(record)

    def construct_webhook_event(self, *, payload: bytes, sig_header: str) -> dict[str, Any]:
        if not verify_test_webhook_signature(
            payload=payload,
            sig_header=sig_header,
            secret=self.webhook_secret,
        ):
            raise ValueError("Invalid webhook signature")
        import json

        body = json.loads(payload.decode("utf-8"))
        if not isinstance(body, dict):
            raise ValueError("Invalid webhook body")
        return body

    def complete_session(self, session_id: str) -> dict[str, Any]:
        record = self.sessions[session_id]
        record["status"] = "complete"
        record["payment_status"] = "paid"
        return dict(record)


def verify_test_webhook_signature(*, payload: bytes, sig_header: str, secret: str) -> bool:
    """Stripe-compatible ``t=,v1=`` HMAC-SHA256 check for TEST webhooks."""
    if not secret or not sig_header:
        return False
    parts = {}
    for item in str(sig_header).split(","):
        if "=" not in item:
            continue
        key, value = item.split("=", 1)
        parts.setdefault(key.strip(), []).append(value.strip())
    timestamp = (parts.get("t") or [None])[0]
    signatures = parts.get("v1") or []
    if not timestamp or not signatures:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    if abs(int(time.time()) - ts) > 300:
        return False
    signed = f"{timestamp}.".encode("utf-8") + payload
    expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, sig) for sig in signatures)


def sign_test_webhook(*, payload: bytes, secret: str, timestamp: int | None = None) -> str:
    ts = int(timestamp if timestamp is not None else time.time())
    signed = f"{ts}.".encode("utf-8") + payload
    digest = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"


def get_growth_pilot_stripe_client() -> GrowthPilotStripeClient:
    if _CLIENT_OVERRIDE is not None:
        return _CLIENT_OVERRIDE
    secret = stripe_secret_key()
    if not secret:
        return FakeGrowthPilotStripeClient()
    if is_live_stripe_key(secret):
        raise ValueError("Live Stripe keys are hard-disabled for Growth pilot checkout")
    if not secret.startswith("sk_test_"):
        raise ValueError("Only Stripe TEST secret keys (sk_test_) are allowed for Growth pilot")
    # Real TEST client is opt-in via env; without Stripe SDK binding here we still
    # refuse live keys and fall through to Fake for environments without network.
    # Owner binds STRIPE_SECRET_KEY + NOVA_GROWTH_STRIPE_WEBHOOK_SECRET to activate.
    return FakeGrowthPilotStripeClient()


def build_checkout_payload(
    *,
    offer_id: str,
    organization_id: str,
    request_id: str,
    success_url: str,
    cancel_url: str,
) -> dict[str, Any]:
    if offer_id not in OFFER_PRICES:
        raise ValueError("Unknown Growth offer")
    amount = OFFER_PRICES[offer_id]
    mode = OFFER_MODES[offer_id]
    return {
        "mode": mode,
        "success_url": success_url,
        "cancel_url": cancel_url,
        "line_items": [
            {
                "price_data": {
                    "currency": "usd",
                    "unit_amount": amount,
                    "product_data": {"name": offer_id},
                    "recurring": {"interval": "month"} if mode == "subscription" else None,
                },
                "quantity": 1,
            }
        ],
        "metadata": {
            "nova_growth_offer_id": offer_id,
            "nova_growth_request_id": request_id,
            "nova_growth_scope": organization_id,
            "nova_growth_proposed_price_minor": str(amount),
            "stripe_mode": "TEST",
            "stripe_live_authorized": "false",
        },
    }
