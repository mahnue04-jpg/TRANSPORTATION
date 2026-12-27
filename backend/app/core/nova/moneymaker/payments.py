"""MoneyMaker payment verification on existing Stripe infrastructure.

Simulated responses are the default until LIVE usage is authorized.
LIVE checkout charges stay disabled unless the owner separately enables them.
TEST and simulated activity never count as LIVE revenue.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Protocol

from app.core.nova.payments.classify import classify_key_mode

PRICE_CENTS = 2900
CURRENCY = "usd"
LIVE_FLAG = "MONEYMAKER_STRIPE_LIVE_AUTHORIZED"
LIVE_CHARGES_FLAG = "MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED"
TEST_API_FLAG = "MONEYMAKER_STRIPE_TEST_API"
CANONICAL_PRODUCTION_ORIGIN = "https://amicor-health-isf.onrender.com"
CANONICAL_MONEYMAKER_PATH = "/nova/moneymaker"
GROWTH_PYTHON_ORIGIN = "https://amicor-health-isf-py.onrender.com"


class MoneyMakerStripeClient(Protocol):
    def create_checkout_session(self, *, payload: dict[str, Any]) -> dict[str, Any]:
        ...

    def retrieve_checkout_session(self, session_id: str) -> dict[str, Any]:
        ...

    def refund_payment(self, payment_intent_id: str, *, amount_cents: int) -> dict[str, Any]:
        ...


_CLIENT_OVERRIDE: ContextVar[MoneyMakerStripeClient | None] = ContextVar(
    "moneymaker_stripe_client_override",
    default=None,
)
_FAKE: "FakeMoneyMakerStripeClient | None" = None
_FAKE_LOCK = threading.Lock()
_SIM_STORE_LOCK = threading.Lock()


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


def live_charges_enabled() -> bool:
    return live_authorized() and _truthy(LIVE_CHARGES_FLAG)


def classify_payment_lane(payment_mode_value: str | None) -> str:
    """Map a stored payment mode onto ACTUAL, TEST, SIMULATED, or BLOCKED_LIVE."""
    mode = str(payment_mode_value or "").strip().upper()
    if mode in {"LIVE", "LIVE_SETTLED"}:
        # Historical verified LIVE settlements stay ACTUAL even if new LIVE
        # charges are currently disabled.
        return "ACTUAL"
    if mode == "TEST":
        return "TEST"
    if mode == "LIVE_BLOCKED":
        return "BLOCKED_LIVE"
    return "SIMULATED"


def moneymaker_checkout_urls() -> dict[str, str]:
    """Return checkout return URLs on the verified canonical Health ISF origin."""
    page = f"{CANONICAL_PRODUCTION_ORIGIN}{CANONICAL_MONEYMAKER_PATH}"
    return {
        "origin": CANONICAL_PRODUCTION_ORIGIN,
        "success_url": page,
        "cancel_url": page,
    }


def payment_mode() -> str:
    key = classify_key_mode(stripe_secret_key())
    if key.mode == "LIVE":
        return "LIVE" if live_authorized() else "LIVE_BLOCKED"
    if key.mode == "TEST" and _truthy(TEST_API_FLAG):
        return "TEST"
    return "SIMULATED"


def _sim_store_path() -> Path:
    configured = str(os.getenv("NOVA_MONEYMAKER_SIM_STORE_PATH") or "").strip()
    if configured:
        return Path(configured)
    if Path("/data/onboarding_docs").is_dir():
        return Path("/data/onboarding_docs/nova_moneymaker_sim_sessions.json")
    return Path(tempfile.gettempdir()) / "nova_moneymaker_sim_sessions.json"


class FakeMoneyMakerStripeClient:
    """Durable simulated Stripe stand-in. Never contacts Stripe or charges a customer."""

    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}
        self.refunds: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._load()

    def _load(self) -> None:
        path = _sim_store_path()
        with _SIM_STORE_LOCK:
            try:
                if not path.is_file():
                    return
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    sessions = data.get("sessions")
                    refunds = data.get("refunds")
                    if isinstance(sessions, dict):
                        self.sessions = {str(k): v for k, v in sessions.items() if isinstance(v, dict)}
                    if isinstance(refunds, dict):
                        self.refunds = {str(k): v for k, v in refunds.items() if isinstance(v, dict)}
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                return

    def _save(self) -> None:
        path = _sim_store_path()
        with _SIM_STORE_LOCK:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                disk_sessions: dict[str, dict[str, Any]] = {}
                disk_refunds: dict[str, dict[str, Any]] = {}
                if path.is_file():
                    try:
                        data = json.loads(path.read_text(encoding="utf-8"))
                        if isinstance(data, dict):
                            if isinstance(data.get("sessions"), dict):
                                disk_sessions = {
                                    str(k): v for k, v in data["sessions"].items() if isinstance(v, dict)
                                }
                            if isinstance(data.get("refunds"), dict):
                                disk_refunds = {
                                    str(k): v for k, v in data["refunds"].items() if isinstance(v, dict)
                                }
                    except (OSError, json.JSONDecodeError, TypeError, ValueError):
                        disk_sessions = {}
                        disk_refunds = {}
                disk_sessions.update(self.sessions)
                disk_refunds.update(self.refunds)
                self.sessions = disk_sessions
                self.refunds = disk_refunds
                tmp = path.with_suffix(path.suffix + ".tmp")
                tmp.write_text(
                    json.dumps({"sessions": self.sessions, "refunds": self.refunds}, separators=(",", ":")),
                    encoding="utf-8",
                )
                tmp.replace(path)
            except OSError:
                return

    def create_checkout_session(self, *, payload: dict[str, Any]) -> dict[str, Any]:
        session_id = f"cs_test_mm_{uuid.uuid4().hex[:16]}"
        intent = f"pi_test_mm_{uuid.uuid4().hex[:16]}"
        metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        amount = int(payload.get("amount_cents") or PRICE_CENTS)
        urls = moneymaker_checkout_urls()
        session = {
            "id": session_id,
            "object": "checkout.session",
            "mode": "payment",
            "status": "open",
            "payment_status": "unpaid",
            "payment_intent": intent,
            "url": f"https://checkout.stripe.test/c/pay/{session_id}",
            "success_url": str(payload.get("success_url") or urls["success_url"]),
            "cancel_url": str(payload.get("cancel_url") or urls["cancel_url"]),
            "metadata": dict(metadata),
            "amount_total": amount,
            "currency": CURRENCY,
            "livemode": False,
        }
        with self._lock:
            self._load()
            self.sessions[session_id] = session
            self._save()
        return dict(session)

    def retrieve_checkout_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            session = self.sessions.get(str(session_id))
            if not session:
                self._load()
                session = self.sessions.get(str(session_id))
            if not session:
                raise KeyError(f"unknown checkout session: {session_id}")
            return dict(session)

    def mark_paid(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            if str(session_id) not in self.sessions:
                self._load()
            session = self.sessions[str(session_id)]
            session["status"] = "complete"
            session["payment_status"] = "paid"
            self._save()
            return dict(session)

    def refund_payment(self, payment_intent_id: str, *, amount_cents: int) -> dict[str, Any]:
        with self._lock:
            if payment_intent_id not in self.refunds:
                self._load()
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
            self._save()
            return dict(refund)


class StripeApiMoneyMakerClient:
    """Existing Stripe SDK adapter. LIVE creates stay blocked unless charges are enabled."""

    def __init__(self, *, api_key: str, allow_create: bool, livemode: bool):
        self.api_key = api_key
        self.allow_create = allow_create
        self.livemode = livemode

    def _client(self) -> Any:
        from stripe import StripeClient

        return StripeClient(self.api_key)

    def _as_dict(self, obj: Any) -> dict[str, Any]:
        if isinstance(obj, dict):
            return dict(obj)
        to_dict = getattr(obj, "to_dict", None)
        if callable(to_dict):
            converted = to_dict()
            return dict(converted) if isinstance(converted, dict) else {}
        return {}

    def create_checkout_session(self, *, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_create:
            raise RuntimeError("MoneyMaker Stripe checkout creation is disabled until owner charge authorization.")
        metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        urls = moneymaker_checkout_urls()
        created = self._client().v1.checkout.sessions.create(
            params={
                "mode": "payment",
                "success_url": payload.get("success_url") or urls["success_url"],
                "cancel_url": payload.get("cancel_url") or urls["cancel_url"],
                "metadata": metadata,
                "line_items": [
                    {
                        "quantity": 1,
                        "price_data": {
                            "currency": CURRENCY,
                            "unit_amount": int(payload.get("amount_cents") or PRICE_CENTS),
                            "product_data": {"name": "AMICOR MoneyMaker website inspection"},
                        },
                    }
                ],
            }
        )
        data = self._as_dict(created)
        data.setdefault("livemode", self.livemode)
        return data

    def retrieve_checkout_session(self, session_id: str) -> dict[str, Any]:
        retrieved = self._client().v1.checkout.sessions.retrieve(str(session_id))
        return self._as_dict(retrieved)

    def refund_payment(self, payment_intent_id: str, *, amount_cents: int) -> dict[str, Any]:
        if self.livemode and not live_charges_enabled():
            raise RuntimeError("MoneyMaker LIVE refunds stay disabled until owner charge authorization.")
        created = self._client().v1.refunds.create(
            params={"payment_intent": payment_intent_id, "amount": int(amount_cents)}
        )
        return self._as_dict(created)


def set_stripe_client_override(client: MoneyMakerStripeClient | None) -> None:
    _CLIENT_OVERRIDE.set(client)


def reset_fake_client() -> FakeMoneyMakerStripeClient:
    """Create a request-local simulated client. Does not replace another request's client."""
    return FakeMoneyMakerStripeClient()


def current_stripe_client_override() -> MoneyMakerStripeClient | None:
    return _CLIENT_OVERRIDE.get()


def request_stripe_client() -> MoneyMakerStripeClient | None:
    """Return the client for one request or service call.

    A context override wins. Simulated mode gets a fresh client so concurrent
    requests do not share process override state. TEST and LIVE clients are
    created only when a payment call needs them.
    """
    override = _CLIENT_OVERRIDE.get()
    if override is not None:
        return override
    if payment_mode() == "SIMULATED":
        return FakeMoneyMakerStripeClient()
    return None


def get_stripe_client(client: MoneyMakerStripeClient | None = None) -> MoneyMakerStripeClient:
    if client is not None:
        return client
    global _FAKE
    override = _CLIENT_OVERRIDE.get()
    if override is not None:
        return override
    mode = payment_mode()
    key = stripe_secret_key()
    if mode == "LIVE_BLOCKED":
        raise RuntimeError("Live Stripe keys are blocked for MoneyMaker until owner authorization.")
    if mode == "LIVE":
        return StripeApiMoneyMakerClient(api_key=key, allow_create=live_charges_enabled(), livemode=True)
    if mode == "TEST":
        return StripeApiMoneyMakerClient(api_key=key, allow_create=True, livemode=False)
    with _FAKE_LOCK:
        if _FAKE is None:
            _FAKE = FakeMoneyMakerStripeClient()
        return _FAKE


def simulated_completion_allowed(client: MoneyMakerStripeClient | None = None) -> bool:
    active = client if client is not None else _CLIENT_OVERRIDE.get()
    if active is not None:
        return callable(getattr(active, "mark_paid", None))
    return payment_mode() == "SIMULATED"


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
    intent = session.get("payment_intent")
    if isinstance(intent, dict):
        intent = intent.get("id")
    intent_id = str(intent or "").strip()
    if not intent_id:
        errors.append("missing_payment_intent")
    return {
        "verified": not errors,
        "errors": errors,
        "session_id": session.get("id"),
        "payment_intent_id": intent_id or None,
        "amount_cents": int(session.get("amount_total") or 0),
        "livemode": bool(session.get("livemode")),
        "payment_mode": "LIVE" if session.get("livemode") else payment_mode(),
    }


WEBHOOK_TOLERANCE_SECONDS = 300


def _parse_stripe_signature_header(signature: str) -> tuple[int | None, list[str]]:
    timestamp = None
    digests: list[str] = []
    for part in str(signature or "").split(","):
        item = part.strip()
        if item.startswith("t="):
            try:
                timestamp = int(item[2:])
            except ValueError:
                return None, []
        elif item.startswith("v1="):
            digest = item[3:].strip()
            if digest:
                digests.append(digest)
    return timestamp, digests


def _verify_stripe_signature_locally(payload: bytes, signature: str, secret: str) -> dict[str, Any]:
    """Stripe-compatible HMAC check with replay window. Never accepts unsigned payloads."""
    import hashlib
    import hmac
    import time

    timestamp, digests = _parse_stripe_signature_header(signature)
    if timestamp is None or not digests:
        return {"ok": False, "error": "invalid_signature"}
    if abs(int(time.time()) - timestamp) > WEBHOOK_TOLERANCE_SECONDS:
        return {"ok": False, "error": "signature_timestamp_out_of_range"}
    signed = f"{timestamp}.".encode("utf-8") + payload
    expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, digest) for digest in digests):
        return {"ok": False, "error": "invalid_signature"}
    try:
        parsed = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"ok": False, "error": "invalid_json"}
    if not isinstance(parsed, dict):
        return {"ok": False, "error": "invalid_event"}
    return {"ok": True, "event": parsed}


def verify_webhook_signature(payload: bytes, signature: str) -> dict[str, Any]:
    secret = webhook_secret()
    if not secret:
        return {"ok": False, "error": "webhook_not_configured"}
    provided = str(signature or "").strip()
    if not provided:
        return {"ok": False, "error": "missing_signature"}
    local = _verify_stripe_signature_locally(payload, provided, secret)
    if not local.get("ok"):
        return local
    try:
        import stripe

        stripe.Webhook.construct_event(payload, provided, secret)
    except ImportError:
        # Local HMAC + replay checks already passed. Missing SDK must not
        # accept an unsigned or stale payload.
        return local
    except Exception:
        return {"ok": False, "error": "invalid_signature"}
    return local


def stripe_signature_header(payload: bytes, secret: str, *, timestamp: int | None = None) -> str:
    """Build a Stripe-compatible signature header for tests. Never logs the secret."""
    import hashlib
    import hmac
    import time

    ts = int(timestamp or time.time())
    signed = f"{ts}.".encode("utf-8") + payload
    digest = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"
