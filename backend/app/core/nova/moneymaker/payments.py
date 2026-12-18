"""MoneyMaker payment verification on existing Stripe infrastructure.

Simulated responses are the default until LIVE usage is authorized.
LIVE keys fail closed. TEST and simulated activity never count as LIVE revenue.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import uuid
from typing import Any, Protocol

from app.core.nova.payments.classify import classify_key_mode

PRICE_CENTS = 2900
CURRENCY = "usd"
LIVE_FLAG = "MONEYMAKER_STRIPE_LIVE_AUTHORIZED"
TEST_API_FLAG = "MONEYMAKER_STRIPE_TEST_API"


class MoneyMakerStripeClient(Protocol):
    def create_checkout_session(self, *, payload: dict[str, Any]) -> dict[str, Any]:
        ...

    def retrieve_checkout_session(self, session_id: str) -> dict[str, Any]:
        ...

    def refund_payment(self, payment_intent_id: str, *, amount_cents: int) -> dict[str, Any]:
        ...


_CLIENT_OVERRIDE: MoneyMakerStripeClient | None = None
_FAKE: "FakeMoneyMakerStripeClient | None" = None


def _truthy(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on", "authorized"}


def stripe_secret_key() -> str:
    return str(os.getenv("STRIPE_SECRET_KEY") or os.getenv("NOVA_GROWTH_STRIPE_SECRET_KEY") or "").strip()


def webhook_secret() -> str:
    return str(
        os.getenv("STRIPE_MONEYMAKER_WEBHOOK_SECRET")
        or os.getenv("STRIPE_WEBHOOK_SECRET")
        or ""
    ).strip()


def live_authorized() -> bool:
    return _truthy(LIVE_FLAG)


def payment_mode() -> str:
    key = classify_key_mode(stripe_secret_key())
    if key.mode == "LIVE":
        return "LIVE" if live_authorized() else "LIVE_BLOCKED"
    if key.mode == "TEST" and _truthy(TEST_API_FLAG):
        return "TEST"
    return "SIMULATED"


class FakeMoneyMakerStripeClient:
    """In-process Stripe stand-in. Never contacts Stripe or charges a customer."""

    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}
        self.refunds: dict[str, dict[str, Any]] = {}

    def create_checkout_session(self, *, payload: dict[str, Any]) -> dict[str, Any]:
        session_id = f"cs_test_mm_{uuid.uuid4().hex[:16]}"
        intent = f"pi_test_mm_{uuid.uuid4().hex[:16]}"
        metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        amount = int(payload.get("amount_cents") or PRICE_CENTS)
        session = {
            "id": session_id,
            "object": "checkout.session",
            "mode": "payment",
            "status": "open",
            "payment_status": "unpaid",
            "payment_intent": intent,
            "url": f"https://checkout.stripe.test/c/pay/{session_id}",
            "metadata": dict(metadata),
            "amount_total": amount,
            "currency": CURRENCY,
            "livemode": False,
        }
        self.sessions[session_id] = session
        return dict(session)

    def retrieve_checkout_session(self, session_id: str) -> dict[str, Any]:
        session = self.sessions.get(str(session_id))
        if not session:
            raise KeyError(f"unknown checkout session: {session_id}")
        return dict(session)

    def mark_paid(self, session_id: str) -> dict[str, Any]:
        session = self.sessions[str(session_id)]
        session["status"] = "complete"
        session["payment_status"] = "paid"
        return dict(session)

    def refund_payment(self, payment_intent_id: str, *, amount_cents: int) -> dict[str, Any]:
        existing = self.refunds.get(payment_intent_id)
        if existing:
            return dict(existing)
        refund = {
            "id": f"re_test_mm_{uuid.uuid4().hex[:16]}",
            "object": "refund",
            "payment_intent": payment_intent_id,
            "amount": int(amount_cents),
            "status": "succeeded",
            "livemode": False,
        }
        self.refunds[payment_intent_id] = refund
        return dict(refund)


def set_stripe_client_override(client: MoneyMakerStripeClient | None) -> None:
    global _CLIENT_OVERRIDE
    _CLIENT_OVERRIDE = client


def reset_fake_client() -> FakeMoneyMakerStripeClient:
    global _FAKE
    _FAKE = FakeMoneyMakerStripeClient()
    return _FAKE


def get_stripe_client() -> MoneyMakerStripeClient:
    global _FAKE
    if _CLIENT_OVERRIDE is not None:
        return _CLIENT_OVERRIDE
    mode = payment_mode()
    if mode == "LIVE_BLOCKED":
        raise RuntimeError("Live Stripe keys are blocked for MoneyMaker until owner authorization.")
    if mode == "LIVE":
        raise RuntimeError("MoneyMaker LIVE Stripe execution is not enabled in this release.")
    if mode == "TEST":
        raise RuntimeError(
            "MoneyMaker TEST Stripe API calls stay simulated until MONEYMAKER_STRIPE_TEST_API "
            "is used with an implemented TEST adapter. Default path is simulated."
        )
    if _FAKE is None:
        _FAKE = FakeMoneyMakerStripeClient()
    return _FAKE


def verify_paid_session(session: dict[str, Any], *, order_id: str, amount_cents: int) -> dict[str, Any]:
    """Accept a payment only when Stripe/session evidence matches the order."""
    errors: list[str] = []
    if str(session.get("payment_status") or "") != "paid":
        errors.append("payment_status_not_paid")
    if str(session.get("status") or "") not in {"complete", "completed"}:
        errors.append("checkout_not_complete")
    if int(session.get("amount_total") or 0) != int(amount_cents):
        errors.append("amount_mismatch")
    if str(session.get("currency") or "").lower() != CURRENCY:
        errors.append("currency_mismatch")
    metadata = session.get("metadata") if isinstance(session.get("metadata"), dict) else {}
    if str(metadata.get("order_id") or "") != str(order_id):
        errors.append("order_mismatch")
    if bool(session.get("livemode")) and not live_authorized():
        errors.append("live_session_blocked")
    intent = str(session.get("payment_intent") or "").strip()
    if not intent:
        errors.append("missing_payment_intent")
    return {
        "verified": not errors,
        "errors": errors,
        "session_id": session.get("id"),
        "payment_intent_id": intent or None,
        "amount_cents": int(session.get("amount_total") or 0),
        "livemode": bool(session.get("livemode")),
        "payment_mode": "LIVE" if session.get("livemode") else payment_mode(),
    }


def verify_webhook_signature(payload: bytes, signature: str) -> dict[str, Any]:
    secret = webhook_secret()
    if not secret:
        return {"ok": False, "error": "webhook_not_configured"}
    provided = str(signature or "").strip()
    if not provided:
        return {"ok": False, "error": "missing_signature"}
    digest = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    # Accept Stripe-style header values that contain the hex digest, or a raw hex digest.
    if hmac.compare_digest(digest, provided) or digest in provided:
        try:
            event = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {"ok": False, "error": "invalid_json"}
        if not isinstance(event, dict):
            return {"ok": False, "error": "invalid_event"}
        return {"ok": True, "event": event}
    return {"ok": False, "error": "invalid_signature"}
