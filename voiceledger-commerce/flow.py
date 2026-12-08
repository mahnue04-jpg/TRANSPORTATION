"""Isolated VoiceLedger Pro TEST-only checkout and fulfillment.

Not imported by the AMICOR production app. No live Stripe keys, charging, or emails.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

from sandbox_policy import PolicyError, checkout_fields, is_test_stripe_secret, validate_paid
from staging_delivery import REFUND_WINDOW_DAYS, VOLUNTARY_REFUND_REASON
from staging_runtime import DeliveryError, HostedDelivery, cloud_delivery_status

SKU = "voiceledger_pro"
PRICE_CENTS = 3900  # approved sandbox subtotal, tax exclusive; not a live charge
# Owner-approved Minnesota sales-tax registration. Do not move this date earlier.
REGISTRATION_EFFECTIVE = date(2027, 1, 1)
FULFILLMENT_EVENTS = frozenset({
    "checkout.session.completed",
    "checkout.session.async_payment_succeeded",
})
REVOCATION_EVENTS = frozenset({
    "charge.refunded",
    "charge.dispute.created",
})
EVENTS = FULFILLMENT_EVENTS | REVOCATION_EVENTS


class CheckoutError(RuntimeError):
    pass


def email_normalized(value: str) -> str:
    value = str(value or "").strip().lower()
    if len(value) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise CheckoutError("A valid customer email is required.")
    return value


@dataclass(frozen=True)
class Settings:
    secret_key: str
    webhook_secret: str
    price_id: str
    db_path: Path
    package_path: Path
    success_url: str
    cancel_url: str
    mode: str = "test"
    max_downloads: int = 3
    token_ttl_seconds: int = 7 * 24 * 3600

    def validate(self, *, cloud: bool = False) -> None:
        if self.mode != "test":
            raise CheckoutError("VoiceLedger checkout is TEST-only.")
        # Prefer restricted TEST keys (rk_test_); still allow sk_test_. Never live.
        if not is_test_stripe_secret(self.secret_key):
            raise CheckoutError("Only Stripe TEST secret or restricted keys are accepted.")
        if not self.webhook_secret.startswith("whsec_") or len(self.webhook_secret) < 12:
            raise CheckoutError("A dedicated Stripe webhook secret is required.")
        if not re.fullmatch(r"price_[a-zA-Z0-9_]+", self.price_id):
            raise CheckoutError("Specify an existing Stripe TEST price ID.")
        for url in (self.success_url, self.cancel_url):
            parts = urlsplit(url)
            if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
                raise CheckoutError("Checkout redirects must use trusted HTTPS URLs.")
            if parts.hostname in {"localhost", "127.0.0.1"}:
                raise CheckoutError("Use HTTPS staging URLs for checkout redirects.")
        if self.max_downloads < 1 or not 60 <= self.token_ttl_seconds <= 30 * 24 * 3600:
            raise CheckoutError("Invalid token delivery policy.")
        if not cloud and (not self.package_path.is_file() or self.package_path.stat().st_size > 30 * 1024 * 1024):
            raise CheckoutError("A private licensed delivery package (up to 30 MB) is required.")

    @classmethod
    def from_env(cls) -> "Settings":
        cloud = cloud_delivery_status()
        if cloud == "incomplete":
            raise CheckoutError("Software delivery credentials are incomplete.")
        required = (
            "VL_STRIPE_TEST_SECRET", "VL_STRIPE_WEBHOOK_SECRET", "VL_STRIPE_TEST_PRICE_ID",
            "VL_CHECKOUT_SUCCESS_URL", "VL_CHECKOUT_CANCEL_URL",
        )
        # Durable local order/outbox store is always required — never fall back to
        # tempfile (ephemeral Render disks would lose entitlements on restart).
        required += ("VL_DATABASE_PATH",)
        if cloud != "ready":
            required += ("VL_PRIVATE_PACKAGE_PATH",)
        if any(not os.getenv(k, "").strip() for k in required):
            raise CheckoutError("VoiceLedger commerce is disabled: explicit TEST configuration is required.")
        database = os.environ["VL_DATABASE_PATH"].strip()
        db_path = Path(database)
        # Block the historical ephemeral default that free Render disks used to
        # auto-select; operators must point at a persistent volume path.
        ephemeral_default = Path(tempfile.gettempdir()) / "voiceledger-commerce-staging.sqlite3"
        try:
            if db_path.resolve() == ephemeral_default.resolve():
                raise CheckoutError(
                    "VL_DATABASE_PATH cannot use the ephemeral default under the system temp directory."
                )
        except OSError:
            pass
        if cloud == "ready":
            package = os.getenv("VL_PRIVATE_PACKAGE_PATH", "").strip() or "cloud-package"
        else:
            package = os.environ["VL_PRIVATE_PACKAGE_PATH"]
        config = cls(
            secret_key=os.environ["VL_STRIPE_TEST_SECRET"].strip(),
            webhook_secret=os.environ["VL_STRIPE_WEBHOOK_SECRET"].strip(),
            price_id=os.environ["VL_STRIPE_TEST_PRICE_ID"].strip(),
            db_path=db_path,
            package_path=Path(package),
            success_url=os.environ["VL_CHECKOUT_SUCCESS_URL"].strip(),
            cancel_url=os.environ["VL_CHECKOUT_CANCEL_URL"].strip(),
            mode=os.getenv("VL_CHECKOUT_MODE", "disabled"),
        )
        config.validate(cloud=cloud == "ready")
        return config


class StripeGateway:
    """Small dedicated Stripe TEST API client. Never falls back to a live key."""

    def __init__(self, config: Settings):
        config.validate()
        self.config = config

    def _request(self, method: str, path: str, params: dict[str, str] | None = None) -> dict:
        url = "https://api.stripe.com/v1/" + path
        data = None
        if method == "GET" and params:
            url += "?" + urlencode(params)
        elif method == "POST":
            data = urlencode(params or {}).encode("utf-8")
        req = Request(url, data=data, method=method, headers={
            "Authorization": "Bearer " + self.config.secret_key,
            "Content-Type": "application/x-www-form-urlencoded",
        })
        try:
            with urlopen(req, timeout=15) as response:
                result = json.loads(response.read(512 * 1024))
        except Exception as exc:
            # Avoid logging secrets or copying Stripe's sensitive error body.
            raise CheckoutError("Stripe TEST API was unavailable.") from exc
        if not isinstance(result, dict):
            raise CheckoutError("Stripe TEST API returned an unexpected response.")
        return result

    def create(self, email: str, order_id: str, customer_use: str) -> dict:
        try:
            fields = checkout_fields(customer_use, order_id, self.config.secret_key)
        except PolicyError as exc:
            raise CheckoutError(str(exc)) from None
        fields.update({
            "customer_email": email,
            "success_url": self.config.success_url,
            "cancel_url": self.config.cancel_url,
        })
        return self._request("POST", "checkout/sessions", fields)

    def retrieve(self, session_id: str) -> dict:
        return self._request("GET", "checkout/sessions/" + session_id, {
            "expand[0]": "line_items",
        })

    def retrieve_payment_intent(self, payment_intent_id: str) -> dict:
        if not isinstance(payment_intent_id, str) or not re.fullmatch(r"pi_[A-Za-z0-9_]{8,255}", payment_intent_id):
            raise CheckoutError("Unexpected payment intent.")
        return self._request("GET", "payment_intents/" + payment_intent_id)


def validate_webhook(raw: bytes, signature: str, secret: str, *, now: int | None = None) -> dict:
    if len(raw) > 1024 * 1024:
        raise CheckoutError("Webhook payload too large.")
    fields = {}
    signatures = []
    for piece in signature.split(","):
        key, sep, value = piece.partition("=")
        if sep and key == "v1":
            signatures.append(value)
        elif sep and key == "t":
            fields[key] = value
    try:
        stamp = int(fields["t"])
    except (ValueError, KeyError):
        raise CheckoutError("Missing webhook timestamp.") from None
    now = int(time.time()) if now is None else now
    if abs(now - stamp) > 300:
        raise CheckoutError("Webhook timestamp is outside the allowed window.")
    expected = hmac.new(secret.encode(), str(stamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, signature_value) for signature_value in signatures):
        raise CheckoutError("Webhook signature verification failed.")
    try:
        event = json.loads(raw)
    except (ValueError, UnicodeError):
        raise CheckoutError("Malformed webhook JSON.") from None
    if not isinstance(event, dict) or not isinstance(event.get("id"), str):
        raise CheckoutError("Malformed Stripe event.")
    if event.get("livemode") is not False:
        raise CheckoutError("Live Stripe events are forbidden.")
    return event


def _cs_test_id(value) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"cs_test_[a-zA-Z0-9_]+", value):
        return value
    return None


def _payment_intent_id(value) -> str | None:
    if isinstance(value, dict):
        value = value.get("id")
    if isinstance(value, str) and re.fullmatch(r"pi_[A-Za-z0-9_]{8,255}", value):
        return value
    return None


def _order_id_from_metadata(meta) -> str | None:
    if not isinstance(meta, dict):
        return None
    sku = meta.get("sku")
    if sku is not None and sku != SKU:
        return None
    order_id = meta.get("order_id")
    if isinstance(order_id, str) and 1 <= len(order_id) <= 80:
        return order_id
    return None


def _session_id_from_metadata(*sources) -> str | None:
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in ("checkout_session_id", "session_id", "cs_id"):
            found = _cs_test_id(source.get(key))
            if found:
                return found
    return None


def _voluntary_refund_closed(paid_at, created_at, now: int) -> bool:
    purchased = int(paid_at or created_at or now)
    return int(now) > purchased + REFUND_WINDOW_DAYS * 24 * 3600


class _ClosingConnection:
    """Close the SQLite handle on context exit so Windows can delete the test database."""

    def __init__(self, connection: sqlite3.Connection):
        self._connection = connection

    def __enter__(self) -> sqlite3.Connection:
        return self._connection

    def __exit__(self, exc_type, exc, tb) -> None:
        self._connection.close()


class Commerce:
    def __init__(self, settings: Settings, gateway: StripeGateway | None = None, today=None, hosted: HostedDelivery | None = None):
        status = "ready" if hosted is not None else cloud_delivery_status()
        if status == "incomplete":
            raise CheckoutError("Software delivery credentials are incomplete.")
        settings.validate(cloud=status == "ready")
        self.settings = settings
        self.gateway = gateway if gateway is not None else StripeGateway(settings)
        self.today = today or (lambda: datetime.now(timezone.utc).date())
        self.hosted = hosted if hosted is not None else (HostedDelivery(SKU) if status == "ready" else None)
        settings.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_database()

    def db(self):
        connection = sqlite3.connect(str(self.settings.db_path), timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=10000")
        connection.execute("PRAGMA journal_mode=DELETE")
        return _ClosingConnection(connection)

    def init_database(self):
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS orders (
                    session_id TEXT PRIMARY KEY, order_id TEXT NOT NULL UNIQUE,
                    email TEXT NOT NULL, customer_use TEXT NOT NULL,
                    price_id TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
                    created_at INTEGER NOT NULL, paid_at INTEGER,
                    payment_intent_id TEXT);
                CREATE TABLE IF NOT EXISTS webhook_events (
                    event_id TEXT PRIMARY KEY, event_type TEXT NOT NULL, processed_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS entitlements (
                    session_id TEXT PRIMARY KEY REFERENCES orders(session_id),
                    token_hash TEXT NOT NULL UNIQUE, expires_at INTEGER NOT NULL,
                    download_count INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS delivery_outbox (
                    session_id TEXT PRIMARY KEY REFERENCES orders(session_id),
                    email TEXT NOT NULL, token TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued',
                    created_at INTEGER NOT NULL);
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(orders)")}
            if "payment_intent_id" not in columns:
                db.execute("ALTER TABLE orders ADD COLUMN payment_intent_id TEXT")
            db.execute(
                "CREATE INDEX IF NOT EXISTS orders_payment_intent_id ON orders(payment_intent_id)"
            )

    def start_checkout(self, email: str, customer_use: str) -> dict:
        email = email_normalized(email)
        try:
            chosen = checkout_fields(customer_use, "pending", self.settings.secret_key)
        except PolicyError as exc:
            raise CheckoutError(str(exc)) from None
        order_id = uuid4().hex
        session = self.gateway.create(email, order_id, customer_use)
        sid = session.get("id", "")
        url = session.get("url", "")
        if not isinstance(sid, str) or not re.fullmatch(r"cs_test_[a-zA-Z0-9_]+", sid):
            raise CheckoutError("Stripe did not return a TEST Checkout Session.")
        parsed = urlsplit(str(url))
        if parsed.scheme != "https" or parsed.hostname != "checkout.stripe.com":
            raise CheckoutError("Stripe did not return a trusted hosted Checkout URL.")
        with self.db() as db:
            db.execute(
                "INSERT INTO orders (session_id,order_id,email,customer_use,price_id,created_at,payment_intent_id) VALUES (?,?,?,?,?,?,?)",
                (
                    sid,
                    order_id,
                    email,
                    customer_use,
                    chosen["line_items[0][price]"],
                    int(time.time()),
                    _payment_intent_id(session.get("payment_intent")),
                ),
            )
        return {"session_id": sid, "url": url, "mode": "test"}

    def _validate_paid_session(self, session: dict, row: sqlite3.Row) -> None:
        if session.get("id") != row["session_id"] or session.get("livemode") is not False:
            raise CheckoutError("Session does not match a Stripe TEST order.")
        if session.get("status") != "complete" or session.get("payment_status") != "paid":
            raise CheckoutError("Checkout payment has not completed.")
        if session.get("mode") != "payment":
            raise CheckoutError("Unexpected Checkout mode.")
        if session.get("client_reference_id") != row["order_id"]:
            raise CheckoutError("Checkout order ID mismatch.")
        meta = session.get("metadata") or {}
        if meta.get("sku") != SKU or meta.get("order_id") != row["order_id"]:
            raise CheckoutError("Product/order metadata mismatch.")
        details = session.get("customer_details") or {}
        actual_email = details.get("email") or session.get("customer_email")
        if email_normalized(actual_email) != row["email"]:
            raise CheckoutError("Customer email mismatch.")
        try:
            validate_paid(
                session,
                use=row["customer_use"],
                order_id=row["order_id"],
                email=row["email"],
                session_id=row["session_id"],
                allow_zero_tax=self.today() < REGISTRATION_EFFECTIVE,
            )
        except PolicyError as exc:
            raise CheckoutError(str(exc)) from None

    def _session_id_from_revocation_object(self, obj: dict) -> str:
        """Map a TEST charge or dispute back to the Checkout Session id orders use."""
        meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
        payment = obj.get("payment_intent")
        nested = payment.get("metadata") if isinstance(payment, dict) and isinstance(payment.get("metadata"), dict) else {}
        session_id = _session_id_from_metadata(meta, obj, nested)
        if session_id:
            return session_id
        order_id = _order_id_from_metadata(meta) or _order_id_from_metadata(nested)
        payment_intent_id = _payment_intent_id(payment)
        with self.db() as db:
            if order_id:
                row = db.execute(
                    "SELECT session_id FROM orders WHERE order_id=?",
                    (order_id,),
                ).fetchone()
                if row:
                    return row["session_id"]
            if payment_intent_id:
                row = db.execute(
                    "SELECT session_id FROM orders WHERE payment_intent_id=?",
                    (payment_intent_id,),
                ).fetchone()
                if row:
                    return row["session_id"]
        remote_order_id = self._order_id_from_payment_intent(payment_intent_id)
        if remote_order_id:
            with self.db() as db:
                row = db.execute(
                    "SELECT session_id FROM orders WHERE order_id=?",
                    (remote_order_id,),
                ).fetchone()
            if row:
                return row["session_id"]
        raise CheckoutError("Revocation event is missing a TEST checkout session id.")

    def _order_id_from_payment_intent(self, payment_intent_id: str | None) -> str | None:
        """Read order_id from PaymentIntent metadata when the webhook left it unexpanded."""
        if not payment_intent_id:
            return None
        retrieve = getattr(self.gateway, "retrieve_payment_intent", None)
        if not callable(retrieve):
            return None
        try:
            payload = retrieve(payment_intent_id)
        except CheckoutError:
            return None
        if not isinstance(payload, dict) or payload.get("livemode") is not False:
            return None
        return _order_id_from_metadata(payload.get("metadata"))

    def _refund_window_closed(self, session_id: str, now: int) -> bool:
        with self.db() as db:
            row = db.execute(
                "SELECT paid_at, created_at FROM orders WHERE session_id=?",
                (session_id,),
            ).fetchone()
        if not row:
            return False
        return _voluntary_refund_closed(row["paid_at"], row["created_at"], now)

    def _acknowledge_closed_refund(self, event_id: str, event_type: str, now: int) -> str:
        """Record a voluntary refund that arrived after the window, without revoking."""
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(
                    "INSERT INTO webhook_events VALUES (?,?,?)",
                    (event_id, event_type, now),
                )
            except sqlite3.IntegrityError:
                db.rollback()
                return "duplicate_event"
            db.commit()
        return "refund_window_closed"

    def _receive_revocation_webhook(self, event: dict, *, now: int) -> str:
        event_type = event.get("type", "")
        obj = ((event.get("data") or {}).get("object") or {})
        if not isinstance(obj, dict):
            raise CheckoutError("Malformed revocation object.")
        session_id = self._session_id_from_revocation_object(obj)
        reason = "dispute" if event_type == "charge.dispute.created" else VOLUNTARY_REFUND_REASON
        with self.db() as db:
            seen = db.execute(
                "SELECT 1 FROM webhook_events WHERE event_id=?",
                (event["id"],),
            ).fetchone()
            row = db.execute(
                "SELECT paid_at, created_at FROM orders WHERE session_id=?",
                (session_id,),
            ).fetchone()
        if seen:
            return "duplicate_event"
        if not row:
            raise CheckoutError("Checkout session was not created by this service.")
        if reason == VOLUNTARY_REFUND_REASON and _voluntary_refund_closed(row["paid_at"], row["created_at"], now):
            return self._acknowledge_closed_refund(event["id"], event_type, now)
        # Record the webhook id only after revoke succeeds. A failure must stay retryable.
        return self.revoke_entitlement(
            session_id,
            reason,
            now=now,
            webhook_event=(event["id"], event_type),
        )

    def receive_webhook(self, raw: bytes, header: str, *, now: int | None = None) -> str:
        event = validate_webhook(raw, header, self.settings.webhook_secret, now=now)
        event_type = event.get("type", "")
        if event_type not in EVENTS:
            return "ignored"
        timestamp = int(time.time()) if now is None else now
        if event_type in REVOCATION_EVENTS:
            return self._receive_revocation_webhook(event, now=timestamp)
        obj = ((event.get("data") or {}).get("object") or {})
        session_id = obj.get("id", "")
        if not isinstance(session_id, str) or not re.fullmatch(r"cs_test_[a-zA-Z0-9_]+", session_id):
            raise CheckoutError("Unexpected session ID.")
        with self.db() as db:
            row = db.execute("SELECT * FROM orders WHERE session_id=?", (session_id,)).fetchone()
        if not row:
            raise CheckoutError("Checkout session was not created by this service.")
        # Retrieve from Stripe server-side. Never trust a browser redirect, or the
        # event's copy of payment status, as proof of purchase.
        session = self.gateway.retrieve(session_id)
        if session.get("payment_status") != "paid":
            return "awaiting_payment"
        self._validate_paid_session(session, row)
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        payment_intent_id = _payment_intent_id(session.get("payment_intent"))
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            # Disputes carry this id and not Checkout Session metadata.
            if payment_intent_id:
                db.execute(
                    "UPDATE orders SET payment_intent_id=COALESCE(payment_intent_id, ?) WHERE session_id=?",
                    (payment_intent_id, session_id),
                )
            if db.execute("SELECT 1 FROM webhook_events WHERE event_id=?", (event["id"],)).fetchone():
                if payment_intent_id:
                    db.commit()
                else:
                    db.rollback()
                return "duplicate_event"
            db.execute("INSERT INTO webhook_events VALUES (?,?,?)", (event["id"], event_type, timestamp))
            current = db.execute("SELECT state FROM orders WHERE session_id=?", (session_id,)).fetchone()
            if not current or current["state"] not in ("pending", "paid"):
                db.commit()
                return "blocked_order"
            already = db.execute("SELECT 1 FROM entitlements WHERE session_id=?", (session_id,)).fetchone()
            if not already:
                if self.hosted is not None:
                    try:
                        self.hosted.persist(
                            session_id=session_id, email=row["email"], token=token, now=timestamp,
                        )
                    except DeliveryError as exc:
                        # Idempotent resume: D1 may already hold the row from a prior
                        # attempt where SQLite failed after HostedDelivery.persist.
                        existing = self.hosted.active_entitlement(session_id)
                        if existing is None:
                            db.rollback()
                            raise CheckoutError("Entitlement was not persisted.") from None
                        resume_hash = str(existing.get("token_hash") or "")
                        if not resume_hash:
                            db.rollback()
                            raise CheckoutError("Entitlement was not persisted.") from None
                        token_hash = resume_hash
                        token = ""  # outbox cannot reconstruct plaintext; operator recovery required
                db.execute("UPDATE orders SET state='paid',paid_at=? WHERE session_id=?",
                           (timestamp, session_id))
                db.execute("INSERT INTO entitlements (session_id,token_hash,expires_at) VALUES (?,?,?)",
                           (session_id, token_hash, timestamp + self.settings.token_ttl_seconds))
                db.execute(
                    "INSERT INTO delivery_outbox (session_id,email,token,created_at,state) VALUES (?,?,?,?,?)",
                    (
                        session_id,
                        row["email"],
                        token,
                        timestamp,
                        "queued" if token else "needs_operator_recovery",
                    ),
                )
            db.commit()
        outcome = "already_fulfilled" if already else "queued_for_delivery"
        if outcome == "queued_for_delivery":
            try:
                from nci_bridge import publish_commerce_event

                publish_commerce_event(
                    "voiceledger.entitlement_issued",
                    session_id=session_id,
                    detail={"outcome": outcome, "sku": "voiceledger_pro"},
                )
            except Exception:  # noqa: BLE001 — NCI reporting must never block fulfillment
                pass
        return outcome

    def status(self, session_id: str) -> dict:
        if not re.fullmatch(r"cs_test_[a-zA-Z0-9_]+", session_id):
            raise CheckoutError("Unknown TEST checkout session.")
        with self.db() as db:
            row = db.execute("SELECT state FROM orders WHERE session_id=?", (session_id,)).fetchone()
            outbox = db.execute(
                "SELECT state, token FROM delivery_outbox WHERE session_id=?",
                (session_id,),
            ).fetchone()
        if not row:
            raise CheckoutError("Unknown TEST checkout session.")
        payload = {
            "status": row["state"],
            "delivery": "manual_test_outbox_only",
            "outbox_state": outbox["state"] if outbox else None,
            "needs_operator_recovery": bool(
                outbox
                and (
                    outbox["state"] == "needs_operator_recovery"
                    or (outbox["state"] == "queued" and not outbox["token"])
                )
            ),
            "token_fingerprint": (
                hashlib.sha256(outbox["token"].encode()).hexdigest()[:12]
                if outbox and outbox["token"]
                else None
            ),
        }
        return payload

    def download(self, token: str) -> bytes:
        if not isinstance(token, str) or len(token) < 35 or len(token) > 128:
            raise CheckoutError("Invalid delivery token.")
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT e.* FROM entitlements e JOIN orders o ON o.session_id=e.session_id WHERE e.token_hash=? AND o.state='paid'", (token_hash,)).fetchone()
            if not row or row["expires_at"] <= int(time.time()) or row["download_count"] >= self.settings.max_downloads:
                db.rollback()
                raise CheckoutError("Delivery access expired or unavailable.")
            if self.hosted is not None:
                try:
                    content = self.hosted.deliver(token)
                except DeliveryError:
                    db.rollback()
                    raise CheckoutError("Delivery access expired or unavailable.") from None
            else:
                content = self.settings.package_path.read_bytes()
            db.execute("UPDATE entitlements SET download_count=download_count+1 WHERE token_hash=?",
                       (token_hash,))
            session_id = row["session_id"]
            download_count = int(row["download_count"] or 0) + 1
            db.commit()
        try:
            from nci_bridge import publish_commerce_event

            publish_commerce_event(
                "voiceledger.download_fulfilled",
                session_id=session_id,
                detail={
                    "download_count": download_count,
                    "bytes": len(content),
                    "sku": "voiceledger_pro",
                },
            )
        except Exception:  # noqa: BLE001 — NCI must never block download
            pass
        return content

    def revoke_entitlement(
        self,
        session_id: str,
        reason: str,
        *,
        now: int,
        webhook_event: tuple[str, str] | None = None,
    ) -> str:
        """Revoke D1 + local SQLite together. Prefer entitlement_admin for review refs."""
        if reason == VOLUNTARY_REFUND_REASON and self._refund_window_closed(session_id, now):
            raise CheckoutError("Voluntary refund window closed.")
        effect = "revoked"
        if self.hosted is not None:
            try:
                effect = self.hosted.revoke(session_id, reason, now)
            except DeliveryError as exc:
                raise CheckoutError(str(exc)) from None
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if webhook_event is not None:
                event_id, event_type = webhook_event
                try:
                    db.execute(
                        "INSERT INTO webhook_events VALUES (?,?,?)",
                        (event_id, event_type, now),
                    )
                except sqlite3.IntegrityError:
                    db.rollback()
                    return "duplicate_event"
            row = db.execute("SELECT state FROM orders WHERE session_id=?", (session_id,)).fetchone()
            if not row:
                db.rollback()
                raise CheckoutError("Unknown test order.")
            db.execute("UPDATE orders SET state='revoked' WHERE session_id=?", (session_id,))
            db.execute("DELETE FROM entitlements WHERE session_id=?", (session_id,))
            db.execute(
                "UPDATE delivery_outbox SET state='revoked',token='' WHERE session_id=?",
                (session_id,),
            )
            db.commit()
        try:
            from nci_bridge import publish_commerce_event

            publish_commerce_event(
                "voiceledger.entitlement_revoked",
                session_id=session_id,
                detail={"reason": reason, "effect": effect},
                severity="medium",
            )
        except Exception:  # noqa: BLE001 — NCI reporting must never block revoke
            pass
        return effect
