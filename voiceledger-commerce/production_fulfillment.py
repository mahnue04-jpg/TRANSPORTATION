"""Production order lifecycle. This module is never loaded by the TEST service."""
from datetime import datetime, timezone
import hashlib
import os
import re
import secrets
from urllib.parse import urlsplit

from flow import CheckoutError, email_normalized
from production_payment import CATALOG, capture_parameters, checkout_fields, read_live_event, verify_fulfillment
from production_runtime import LiveD1, LiveStripe
from sandbox_policy import SKU
from staging_delivery import SUPPORT_MONTHS, add_months


class PurchaseUnavailable(CheckoutError):
    pass


MAX_DOWNLOADS = 3
PAYMENT_EVENTS = {"checkout.session.completed", "payment_intent.succeeded"}
REVERSAL_EVENTS = {"charge.refunded", "charge.dispute.created"}


def code_hash(code):
    if not isinstance(code, str) or not re.fullmatch(r"[a-f0-9]{64}", code):
        raise PurchaseUnavailable("Purchase unavailable.")
    return hashlib.sha256(b"voiceledger-live-recovery-v1:\0" + bytes.fromhex(code)).hexdigest()


class ProductionFulfillment:
    def __init__(self, settings, *, stripe=None, query=None, now=None, sales_enabled=None):
        settings.validate()
        self.settings = settings
        self.stripe = stripe if stripe is not None else LiveStripe(settings)
        self.query = query if query is not None else LiveD1(settings)
        self.now = now if now is not None else lambda: datetime.now(timezone.utc)
        self.sales_enabled = sales_enabled if sales_enabled is not None else self._sales_flag

    @staticmethod
    def _sales_flag():
        return os.getenv("VL_PROD_NEW_SALES") == "enabled"

    def _row(self, statement, args):
        rows = self.query(statement, args)
        return rows[0] if rows else None

    def _launch(self):
        if not self.sales_enabled():
            raise PurchaseUnavailable("Checkout is closed.")
        registration = self.stripe.request("tax/registrations/" + self.settings.tax_registration)
        if registration.get("id") != self.settings.tax_registration:
            raise CheckoutError("The configured tax registration could not be verified.")
        return {"now": self.now(), "registration": registration, "enabled": True}

    def begin(self, *, code, email, use):
        if use not in CATALOG:
            raise PurchaseUnavailable("Unknown license.")
        if not self.sales_enabled():
            raise PurchaseUnavailable("Checkout is closed.")
        catalog = CATALOG[use]
        email = email_normalized(email)
        digest = code_hash(code)
        order = {"order_id": digest[:32], "email": email, "customer_use": use}
        launch = self._launch()
        fields = checkout_fields(
            order, price=self.stripe.request("prices/" + catalog.price),
            product=self.stripe.request("products/" + catalog.product), **launch,
        )
        self.settings.read_package()
        self.query("""
            INSERT INTO vl_live_orders(order_id,email,customer_use,recovery_hash,package_hash,package_version,created_at)
            VALUES (?,?,?,?,?,?,?) ON CONFLICT(order_id) DO NOTHING
        """, [order["order_id"], email, use, digest, self.settings.package_hash,
              self.settings.package_version, int(self.now().timestamp())])
        saved = self._row("SELECT * FROM vl_live_orders WHERE order_id=?", [order["order_id"]])
        if (not saved or saved["state"] != "pending" or saved["recovery_hash"] != digest
            or saved["email"] != email or saved["customer_use"] != use
            or saved["package_hash"] != self.settings.package_hash
            or saved["package_version"] != self.settings.package_version):
            raise PurchaseUnavailable("Checkout unavailable for this order.")
        fields.update(
            success_url=self.settings.origin + "/complete",
            cancel_url=self.settings.origin + "/cancel",
        )
        session = self.stripe.request("checkout/sessions", params=fields,
                                      idempotency="voiceledger-live-checkout-" + order["order_id"])
        sid, url = session.get("id", ""), session.get("url", "")
        link = urlsplit(url)
        if (not re.fullmatch(r"cs_live_[A-Za-z0-9_]+", sid) or session.get("livemode") is not True
            or session.get("client_reference_id") != order["order_id"] or session.get("status") != "open"
            or link.scheme != "https" or link.netloc != "checkout.stripe.com"):
            raise CheckoutError("Unexpected production Checkout Session.")
        bound = self._row("""
            UPDATE vl_live_orders SET session_id=? WHERE order_id=? AND state='pending'
              AND (session_id IS NULL OR session_id=?) RETURNING order_id
        """, [sid, order["order_id"], sid])
        if not bound:
            raise CheckoutError("Checkout could not be attached to the order.")
        return url

    def receive(self, raw, signature):
        event = read_live_event(raw, signature, self.settings.signing_secret)
        kind = event.get("type")
        obj = (event.get("data") or {}).get("object")
        if kind not in PAYMENT_EVENTS | REVERSAL_EVENTS:
            return "ignored"
        if not isinstance(obj, dict) or obj.get("livemode") is not True:
            raise CheckoutError("Unexpected live Stripe event.")
        if kind in REVERSAL_EVENTS:
            return self._revoke(obj, kind)
        metadata = obj.get("metadata") or {}
        if metadata.get("sku") != SKU:
            return "ignored"
        order = self._row("SELECT * FROM vl_live_orders WHERE order_id=?", [metadata.get("order_id")])
        if not order or not order["session_id"]:
            raise CheckoutError("Live order is not available yet.")
        if order["state"] == "revoked":
            return "revoked"
        session = self.stripe.retrieve(order["session_id"])
        intent = session.get("payment_intent") or {}
        event_target = order["session_id"] if kind == "checkout.session.completed" else intent.get("id")
        if not event_target or obj.get("id") != event_target:
            raise CheckoutError("Live event does not match its order.")
        if kind == "checkout.session.completed" and intent.get("status") == "requires_capture":
            self._require_package(order)
            payment, params = capture_parameters(session, order, **self._launch())
            self._bind_payment(order, payment)
            self.stripe.request(f"payment_intents/{payment}/capture", params=params,
                                idempotency="voiceledger-live-capture-" + order["order_id"])
            # Re-read Stripe after the capture. A PaymentIntent event can also resume this write.
            session = self.stripe.retrieve(order["session_id"])
        verify_fulfillment(session, order)
        payment = session["payment_intent"]["id"]
        self._bind_payment(order, payment)
        row = self._row("""
            UPDATE vl_live_orders SET state='paid', paid_at=COALESCE(paid_at,?),
                   license_id=COALESCE(license_id,?)
            WHERE order_id=? AND payment_intent=? AND state IN ('pending','paid')
            RETURNING license_id
        """, [int(self.now().timestamp()), secrets.token_hex(16), order["order_id"], payment])
        return "fulfilled" if row else "revoked"

    def _bind_payment(self, order, payment):
        if not self._row("""
            UPDATE vl_live_orders SET payment_intent=? WHERE order_id=? AND state<>'revoked'
              AND (payment_intent IS NULL OR payment_intent=?) RETURNING order_id
        """, [payment, order["order_id"], payment]):
            raise CheckoutError("Order payment no longer matches.")

    def _revoke(self, obj, kind):
        charge_id = obj.get("id") if kind == "charge.refunded" else obj.get("charge")
        if not re.fullmatch(r"ch_[A-Za-z0-9]+", str(charge_id)):
            raise CheckoutError("Unexpected reversal charge.")
        charge = self.stripe.request("charges/" + charge_id)
        pi = charge.get("payment_intent")
        if (charge.get("livemode") is not True or charge.get("id") != charge_id
            or not re.fullmatch(r"pi_[A-Za-z0-9]+", str(pi))):
            raise CheckoutError("Reversal does not match a live charge.")
        amount_refunded = charge.get("amount_refunded")
        if kind == "charge.refunded" and not (type(amount_refunded) is int and amount_refunded > 0):
            raise CheckoutError("Refund not independently verified.")
        if kind == "charge.dispute.created" and charge.get("disputed") is not True:
            raise CheckoutError("Dispute not independently verified.")
        row = self._row("SELECT order_id FROM vl_live_orders WHERE payment_intent=?", [pi])
        if not row:
            intent = self.stripe.request("payment_intents/" + pi)
            if intent.get("livemode") is not True or intent.get("id") != pi:
                raise CheckoutError("Unexpected reversal PaymentIntent.")
            meta = intent.get("metadata") or {}
            if meta.get("sku") != SKU:
                return "ignored"
            raise CheckoutError("Live order payment is not bound yet.")
        self.query("UPDATE vl_live_orders SET state='revoked' WHERE order_id=? AND payment_intent=?",
                   [row["order_id"], pi])
        return "revoked"

    def _lookup(self, code):
        digest = code_hash(code)
        order = self._row("SELECT * FROM vl_live_orders WHERE recovery_hash=?", [digest])
        if not order:
            raise PurchaseUnavailable("Purchase unavailable.")
        return order

    def purchase(self, code):
        order = self._lookup(code)
        if order["state"] != "paid":
            return {"status": order["state"]}
        verify_fulfillment(self.stripe.retrieve(order["session_id"]), order)
        latest = self._lookup(code)
        if latest["state"] != "paid" or latest["order_id"] != order["order_id"]:
            raise PurchaseUnavailable("Purchase unavailable.")
        return {
            "status": "paid",
            "license": {
                "product": "VoiceLedger Pro", "license_id": latest["license_id"],
                "license_type": latest["customer_use"], "version": latest["package_version"],
                "issued_at": latest["paid_at"], "support_until": add_months(latest["paid_at"], SUPPORT_MONTHS),
            },
            "downloads_remaining": max(0, MAX_DOWNLOADS - latest["downloads"]),
        }

    def _require_package(self, order):
        if (order["package_hash"] != self.settings.package_hash
            or order["package_version"] != self.settings.package_version):
            raise CheckoutError("The purchased version is unavailable.")
        return self.settings.read_package()

    def download(self, code):
        order = self._lookup(code)
        if order["state"] != "paid":
            raise PurchaseUnavailable("Purchase unavailable.")
        verify_fulfillment(self.stripe.retrieve(order["session_id"]), order)
        package = self._require_package(order)
        row = self._row("""
            UPDATE vl_live_orders SET downloads=downloads+1
            WHERE order_id=? AND state='paid' AND recovery_hash=? AND downloads<? RETURNING downloads
        """, [order["order_id"], order["recovery_hash"], MAX_DOWNLOADS])
        if not row:
            raise PurchaseUnavailable("Download access unavailable.")
        return package

    def replace_recovery(self, session_id, reviewed_email, reference):
        """Reissue access after private identity verification by a trusted operator."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", reference):
            raise PurchaseUnavailable("A private case reference is required.")
        order = self._row("SELECT * FROM vl_live_orders WHERE session_id=? AND state='paid'", [session_id])
        if not order or order["email"] != email_normalized(reviewed_email):
            raise PurchaseUnavailable("Purchase unavailable.")
        verify_fulfillment(self.stripe.retrieve(session_id), order)
        code = secrets.token_hex(32)
        inserted = self._row("""
            INSERT INTO vl_live_recovery_events(reference,order_id,previous_hash,next_hash,created_at)
            VALUES (?,?,?,?,?) ON CONFLICT(reference) DO NOTHING RETURNING reference
        """, [reference, order["order_id"], order["recovery_hash"], code_hash(code), int(self.now().timestamp())])
        if not inserted:
            raise PurchaseUnavailable("Case reference already used.")
        return code
