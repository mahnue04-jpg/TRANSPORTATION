"""Isolated CFSS sandbox checkout. Not mounted in the AMICOR application.

No public route, live key, email, or Operations checkout path.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from pathlib import Path

from sandbox_policy import PolicyError, checkout_fields, validate_paid
from staging_runtime import DeliveryError, HostedDelivery, cloud_delivery_status

REGISTRATION_EFFECTIVE = date(2027, 1, 1)
EVENTS = frozenset({"checkout.session.completed", "checkout.session.async_payment_succeeded"})


class CheckoutError(RuntimeError):
    pass


def validate_webhook(raw: bytes, signature: str, secret: str, *, now: int | None = None) -> dict:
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
    except (KeyError, ValueError):
        raise CheckoutError("Missing webhook timestamp.") from None
    now = int(time.time()) if now is None else now
    if abs(now - stamp) > 300:
        raise CheckoutError("Webhook timestamp is outside the allowed window.")
    expected = hmac.new(secret.encode(), str(stamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, item) for item in signatures):
        raise CheckoutError("Webhook signature verification failed.")
    event = json.loads(raw)
    if event.get("livemode") is not False:
        raise CheckoutError("Live Stripe events are forbidden.")
    return event


class _Closing:
    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        return self.connection

    def __exit__(self, exc_type, exc, tb):
        self.connection.close()


class Checkout:
    def __init__(self, *, secret_key: str, webhook_secret: str, db_path: Path, package_path: Path, gateway, today=None, hosted: HostedDelivery | None = None):
        if not str(secret_key).startswith("sk_test_"):
            raise CheckoutError("TEST key required")
        status = "ready" if hosted is not None else cloud_delivery_status()
        if status == "incomplete":
            raise CheckoutError("Software delivery credentials are incomplete.")
        self.secret_key = secret_key
        self.webhook_secret = webhook_secret
        self.db_path = Path(db_path)
        self.package_path = Path(package_path)
        self.gateway = gateway
        self.today = today or (lambda: datetime.now(timezone.utc).date())
        self.hosted = hosted if hosted is not None else (HostedDelivery("cfss_budget_copilot") if status == "ready" else None)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def hosted_status(self) -> dict:
        return {
            "checkout_enabled": False,
            "production_checkout": False,
            "sales_enabled": False,
            "cloud_delivery": cloud_delivery_status() if self.hosted is None else "ready",
            "sku": "cfss_budget_copilot",
        }

    def db(self):
        connection = sqlite3.connect(self.db_path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=DELETE")
        return _Closing(connection)

    def _init(self):
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS orders (
                    session_id TEXT PRIMARY KEY, order_id TEXT NOT NULL UNIQUE,
                    email TEXT NOT NULL, customer_use TEXT NOT NULL, price_id TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'pending', created_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS webhook_events (
                    event_id TEXT PRIMARY KEY, processed_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS entitlements (
                    session_id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE,
                    expires_at INTEGER NOT NULL, download_count INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS delivery_outbox (
                    session_id TEXT PRIMARY KEY, token TEXT NOT NULL, state TEXT NOT NULL);
            """)

    def start(self, email: str, customer_use: str) -> dict:
        try:
            fields = checkout_fields(customer_use, "pending", self.secret_key)
        except PolicyError as exc:
            raise CheckoutError(str(exc)) from None
        order_id = secrets.token_hex(16)
        session = self.gateway.create(email, order_id, customer_use)
        session_id = session["id"]
        if not str(session_id).startswith("cs_test_"):
            raise CheckoutError("TEST session required")
        with self.db() as db:
            db.execute(
                "INSERT INTO orders (session_id,order_id,email,customer_use,price_id,created_at) VALUES (?,?,?,?,?,?)",
                (session_id, order_id, email.strip().lower(), customer_use, fields["line_items[0][price]"], int(time.time())),
            )
        return {"session_id": session_id, "url": session["url"], "mode": "test", "sales_enabled": False}

    def receive(self, raw: bytes, header: str, *, now: int | None = None) -> str:
        event = validate_webhook(raw, header, self.webhook_secret, now=now)
        if event.get("type") not in EVENTS:
            return "ignored"
        session_id = event["data"]["object"]["id"]
        with self.db() as db:
            row = db.execute("SELECT * FROM orders WHERE session_id=?", (session_id,)).fetchone()
        if not row:
            raise CheckoutError("Unknown order")
        session = self.gateway.retrieve(session_id)
        if session.get("payment_status") != "paid":
            return "awaiting_payment"
        try:
            validate_paid(
                session, use=row["customer_use"], order_id=row["order_id"], email=row["email"],
                session_id=row["session_id"], allow_zero_tax=self.today() < REGISTRATION_EFFECTIVE,
            )
        except PolicyError as exc:
            raise CheckoutError(str(exc)) from None
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        stamp = int(time.time()) if now is None else now
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM webhook_events WHERE event_id=?", (event["id"],)).fetchone():
                db.rollback()
                return "duplicate_event"
            db.execute("INSERT INTO webhook_events VALUES (?,?)", (event["id"], stamp))
            current = db.execute("SELECT state FROM orders WHERE session_id=?", (session_id,)).fetchone()
            if current["state"] not in ("pending", "paid"):
                db.commit()
                return "blocked_order"
            already = db.execute("SELECT 1 FROM entitlements WHERE session_id=?", (session_id,)).fetchone()
            if not already:
                if self.hosted is not None:
                    try:
                        self.hosted.persist(session_id=session_id, email=row["email"], token=token, now=stamp)
                    except DeliveryError:
                        db.rollback()
                        raise CheckoutError("Entitlement was not persisted.") from None
                db.execute("UPDATE orders SET state='paid' WHERE session_id=?", (session_id,))
                db.execute("INSERT INTO entitlements VALUES (?,?,?,0)", (session_id, token_hash, stamp + 86400))
                db.execute("INSERT INTO delivery_outbox VALUES (?,?, 'queued')", (session_id, token))
            db.commit()
        return "already_fulfilled" if already else "queued_for_delivery"

    def download(self, token: str) -> bytes:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT e.expires_at, e.download_count FROM entitlements e JOIN orders o ON o.session_id=e.session_id "
                "WHERE e.token_hash=? AND o.state='paid'",
                (token_hash,),
            ).fetchone()
            if not row or row["expires_at"] <= int(time.time()) or row["download_count"] >= 1:
                db.rollback()
                raise CheckoutError("Delivery unavailable")
            if self.hosted is not None:
                try:
                    payload = self.hosted.deliver(token)
                except DeliveryError:
                    db.rollback()
                    raise CheckoutError("Delivery unavailable") from None
            else:
                payload = self.package_path.read_bytes()
            db.execute("UPDATE entitlements SET download_count=download_count+1 WHERE token_hash=?", (token_hash,))
            db.commit()
        return payload

    def revoke(self, session_id: str, reason: str, *, now: int | None = None) -> str:
        if self.hosted is not None:
            try:
                result = self.hosted.revoke(session_id, reason, int(time.time()) if now is None else now)
            except DeliveryError as exc:
                raise CheckoutError(str(exc)) from None
            with self.db() as db:
                db.execute("UPDATE orders SET state='revoked' WHERE session_id=?", (session_id,))
                db.execute("UPDATE delivery_outbox SET token='', state='revoked' WHERE session_id=?", (session_id,))
            return result
        if reason not in {"refund", "dispute"}:
            raise CheckoutError("Unsupported reversal")
        with self.db() as db:
            row = db.execute("SELECT state FROM orders WHERE session_id=?", (session_id,)).fetchone()
            if not row:
                raise CheckoutError("Unknown order")
            db.execute("UPDATE orders SET state='revoked' WHERE session_id=?", (session_id,))
            db.execute("UPDATE delivery_outbox SET token='', state='revoked' WHERE session_id=?", (session_id,))
        return "revoked"
