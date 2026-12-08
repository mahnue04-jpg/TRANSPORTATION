"""Focused non-network tests for VoiceLedger TEST checkout and private fulfillment."""
import gc
import hashlib
import hmac
import json
import tempfile
import time
from pathlib import Path
import unittest

from datetime import date

from flow import REGISTRATION_EFFECTIVE, CheckoutError, Commerce, Settings, validate_webhook
from sandbox_policy import VARIANTS
from staging_runtime import DeliveryError


class FakeStripe:
    def __init__(self, config):
        self.config = config
        self.session = None
        self.retrieved = 0

    def create(self, email, order_id, customer_use="business"):
        sid = "cs_test_voiceledger_purchase_1"
        variant = VARIANTS[customer_use]
        tax = 352
        self.session = {
            "id": sid, "livemode": False, "status": "open", "payment_status": "unpaid",
            "mode": "payment", "currency": "usd", "client_reference_id": order_id,
            "customer_email": email,
            "customer_details": {"email": email, "address": {"country": "US", "state": "MN", "postal_code": "55411"}},
            "metadata": {"sku": "voiceledger_pro", "order_id": order_id, "customer_use": customer_use},
            "automatic_tax": {"enabled": True, "status": "complete"},
            "line_items": {"data": [{
                "quantity": 1, "amount_subtotal": 3900, "amount_tax": tax, "amount_total": 3900 + tax,
                "price": {"id": variant.price, "product": variant.product, "livemode": False,
                          "currency": "usd", "type": "one_time", "tax_behavior": "exclusive", "unit_amount": 3900},
            }], "has_more": False},
            "total_details": {"amount_tax": tax, "amount_discount": 0, "amount_shipping": 0},
            "amount_subtotal": 3900, "amount_total": 3900 + tax,
            "url": "https://checkout.stripe.com/c/pay/cs_test_voiceledger_purchase_1",
        }
        return dict(self.session)

    def retrieve(self, session_id):
        self.retrieved += 1
        if session_id != self.session["id"]:
            raise CheckoutError("Unknown session.")
        return dict(self.session)


def signed_event(
    secret,
    event_id="evt_test_paid",
    sid="cs_test_voiceledger_purchase_1",
    event_type="checkout.session.completed",
    ts=None,
    livemode=False,
    obj=None,
):
    ts = ts or int(time.time())
    payload_obj = obj if obj is not None else {"id": sid}
    raw = json.dumps(
        {"id": event_id, "type": event_type, "livemode": livemode, "data": {"object": payload_obj}}
    ).encode()
    sig = hmac.new(secret.encode(), str(ts).encode() + b"." + raw, hashlib.sha256).hexdigest()
    return raw, f"t={ts},v1={sig}"


class CommerceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._close_temp)
        root = Path(self.tmp.name)
        package = root / "licensed.zip"
        package.write_bytes(b"fake licensed ZIP for local tests only")
        self.config = Settings(
            secret_key="sk_test_testing_only", webhook_secret="whsec_testing_only",
            price_id="price_test_voiceledger", db_path=root / "orders.sqlite3",
            package_path=package,
            success_url="https://staging.example.com/complete",
            cancel_url="https://staging.example.com/cancel",
            max_downloads=1,
        )
        self.fake = FakeStripe(self.config)
        self.store = Commerce(self.config, self.fake)
        self.order = self.store.start_checkout("  customer@example.com  ", "business")

    def _close_temp(self):
        gc.collect()
        for _ in range(8):
            try:
                self.tmp.cleanup()
                return
            except PermissionError:
                gc.collect()
                time.sleep(0.05)
        self.tmp.cleanup()

    def paid(self):
        self.fake.session["payment_status"] = "paid"
        self.fake.session["status"] = "complete"

    def test_start_is_test_only_and_no_fulfillment(self):
        self.assertTrue(self.order["session_id"].startswith("cs_test_"))
        self.assertEqual(self.store.status(self.order["session_id"])["status"], "pending")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0], 0)

    def test_signed_webhook_requires_actual_verified_payment(self):
        raw, sig = signed_event(self.config.webhook_secret)
        self.assertEqual(self.store.receive_webhook(raw, sig), "awaiting_payment")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0], 0)
        self.paid()
        self.assertEqual(self.store.receive_webhook(raw, sig), "queued_for_delivery")
        self.assertEqual(self.store.status(self.order["session_id"])["status"], "paid")
        self.assertEqual(self.store.receive_webhook(raw, sig), "duplicate_event")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM delivery_outbox").fetchone()[0], 1)

    def test_signed_event_with_second_event_id_cannot_duplicate_delivery(self):
        self.paid()
        raw, sig = signed_event(self.config.webhook_secret, "evt_first")
        raw2, sig2 = signed_event(self.config.webhook_secret, "evt_second")
        self.assertEqual(self.store.receive_webhook(raw, sig), "queued_for_delivery")
        self.assertEqual(self.store.receive_webhook(raw2, sig2), "already_fulfilled")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM delivery_outbox").fetchone()[0], 1)

    def test_private_delivery_token_expires_after_limit(self):
        self.paid()
        raw, sig = signed_event(self.config.webhook_secret)
        self.store.receive_webhook(raw, sig)
        with self.store.db() as db:
            token = db.execute("SELECT token FROM delivery_outbox").fetchone()[0]
        self.assertEqual(self.store.download(token), b"fake licensed ZIP for local tests only")
        with self.assertRaises(CheckoutError):
            self.store.download(token)
        with self.assertRaises(CheckoutError):
            self.store.download("not-valid")

    def test_invalid_signature_and_live_webhooks_fail_closed(self):
        raw, sig = signed_event(self.config.webhook_secret)
        with self.assertRaises(CheckoutError):
            validate_webhook(raw, "t=123,v1=deadbeef", self.config.webhook_secret)
        with self.assertRaises(CheckoutError):
            validate_webhook(raw, sig, "whsec_not_same")
        raw_live, sig_live = signed_event(self.config.webhook_secret, livemode=True)
        with self.assertRaises(CheckoutError):
            self.store.receive_webhook(raw_live, sig_live)

    def test_wrong_price_wrong_customer_wrong_quantity_are_rejected(self):
        self.paid()
        raw, sig = signed_event(self.config.webhook_secret)
        self.fake.session["line_items"]["data"][0]["price"]["unit_amount"] = 100
        with self.assertRaises(CheckoutError):
            self.store.receive_webhook(raw, sig)
        self.fake.session["line_items"]["data"][0]["price"]["unit_amount"] = 3900
        self.fake.session["customer_email"] = "wrong@example.com"
        self.fake.session["customer_details"]["email"] = "wrong@example.com"
        with self.assertRaises(CheckoutError):
            self.store.receive_webhook(raw, sig)
        self.fake.session["customer_email"] = "customer@example.com"
        self.fake.session["customer_details"]["email"] = "customer@example.com"
        self.fake.session["line_items"]["has_more"] = True
        with self.assertRaises(CheckoutError):
            self.store.receive_webhook(raw, sig)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0], 0)

    def test_unapproved_live_key_rejected(self):
        bad = Settings(**{**vars(self.config), "secret_key": "sk_live_unsafe"})
        with self.assertRaises(CheckoutError):
            bad.validate()
        bad_rk = Settings(**{**vars(self.config), "secret_key": "rk_live_unsafe"})
        with self.assertRaises(CheckoutError):
            bad_rk.validate()
        bad_mode = Settings(**{**vars(self.config), "mode": "live"})
        with self.assertRaises(CheckoutError):
            bad_mode.validate()

    def test_restricted_test_key_accepted_for_settings(self):
        ok = Settings(**{**vars(self.config), "secret_key": "rk_test_restricted_ok"})
        ok.validate()

    def test_registration_date_controls_zero_tax(self):
        self.assertEqual(REGISTRATION_EFFECTIVE, date(2027, 1, 1))
        self.paid()
        item = self.fake.session["line_items"]["data"][0]
        item.update(amount_tax=0, amount_total=3900)
        self.fake.session["total_details"]["amount_tax"] = 0
        self.fake.session["amount_total"] = 3900
        raw, sig = signed_event(self.config.webhook_secret)
        # Day before registration: zero tax may be authorized for TEST fulfillment.
        self.store.today = lambda: date(2026, 12, 31)
        self.assertEqual(self.store.receive_webhook(raw, sig), "queued_for_delivery")
        # Effective date and after: zero tax must fail closed.
        for day in (date(2027, 1, 1), date(2027, 1, 2)):
            with self.subTest(day=str(day)):
                self.store.today = lambda d=day: d
                raw2, sig2 = signed_event(
                    self.config.webhook_secret, f"evt_after_registration_{day.isoformat()}"
                )
                with self.assertRaises(CheckoutError):
                    self.store.receive_webhook(raw2, sig2)

    def test_personal_price_is_isolated_from_business(self):
        with self.store.db() as db:
            row = db.execute("SELECT customer_use, price_id FROM orders WHERE session_id=?",
                             (self.order["session_id"],)).fetchone()
        self.assertEqual(tuple(row), ("business", VARIANTS["business"].price))
        self.paid()
        price = self.fake.session["line_items"]["data"][0]["price"]
        price["id"] = VARIANTS["personal"].price
        price["product"] = VARIANTS["personal"].product
        self.fake.session["metadata"]["customer_use"] = "personal"
        raw, sig = signed_event(self.config.webhook_secret)
        with self.assertRaises(CheckoutError):
            self.store.receive_webhook(raw, sig)

    def test_personal_and_business_fulfillment_download(self):
        """Offline FakeStripe: personal and business each get entitlement + one download."""
        for use in ("personal", "business"):
            with self.subTest(use=use):
                root = Path(self.tmp.name) / use
                root.mkdir(exist_ok=True)
                package = root / "licensed.zip"
                package.write_bytes(f"fake-{use}-zip".encode())
                config = Settings(
                    secret_key="rk_test_restricted_fulfillment",
                    webhook_secret="whsec_testing_only",
                    price_id="price_test_voiceledger",
                    db_path=root / "orders.sqlite3",
                    package_path=package,
                    success_url="https://staging.example.com/complete",
                    cancel_url="https://staging.example.com/cancel",
                    max_downloads=1,
                )
                fake = FakeStripe(config)
                store = Commerce(config, fake)
                order = store.start_checkout(f"{use}@example.com", use)
                self.assertEqual(order["mode"], "test")
                with store.db() as db:
                    row = db.execute(
                        "SELECT customer_use, price_id, email FROM orders WHERE session_id=?",
                        (order["session_id"],),
                    ).fetchone()
                self.assertEqual(row["customer_use"], use)
                self.assertEqual(row["price_id"], VARIANTS[use].price)
                fake.session["status"] = "complete"
                fake.session["payment_status"] = "paid"
                raw, sig = signed_event(
                    config.webhook_secret,
                    event_id=f"evt_{use}_paid",
                    sid=order["session_id"],
                )
                self.assertEqual(store.receive_webhook(raw, sig), "queued_for_delivery")
                with store.db() as db:
                    outbox = db.execute(
                        "SELECT token, state FROM delivery_outbox WHERE session_id=?",
                        (order["session_id"],),
                    ).fetchone()
                self.assertEqual(outbox["state"], "queued")
                payload = store.download(outbox["token"])
                self.assertEqual(payload, f"fake-{use}-zip".encode())

    def test_unknown_checkout_rejected(self):
        self.paid()
        raw, sig = signed_event(self.config.webhook_secret, sid="cs_test_other")
        with self.assertRaises(CheckoutError):
            self.store.receive_webhook(raw, sig)

    def _fulfill(self):
        self.paid()
        raw, sig = signed_event(self.config.webhook_secret)
        self.assertEqual(self.store.receive_webhook(raw, sig), "queued_for_delivery")
        with self.store.db() as db:
            token = db.execute("SELECT token FROM delivery_outbox").fetchone()[0]
        return token

    def test_signed_refund_webhook_revokes_and_replays(self):
        token = self._fulfill()
        self.assertEqual(self.store.download(token), b"fake licensed ZIP for local tests only")
        refund_obj = {
            "id": "ch_test_refund_1",
            "object": "charge",
            "metadata": {"checkout_session_id": self.order["session_id"]},
        }
        raw, sig = signed_event(
            self.config.webhook_secret,
            event_id="evt_refund_1",
            event_type="charge.refunded",
            obj=refund_obj,
        )
        self.assertEqual(self.store.receive_webhook(raw, sig), "revoked")
        with self.assertRaises(CheckoutError):
            self.store.download(token)
        with self.store.db() as db:
            self.assertEqual(
                db.execute("SELECT state FROM orders WHERE session_id=?", (self.order["session_id"],)).fetchone()[0],
                "revoked",
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM entitlements WHERE session_id=?", (self.order["session_id"],)).fetchone()[0],
                0,
            )
        # Replay is idempotent at the webhook event layer.
        self.assertEqual(self.store.receive_webhook(raw, sig), "duplicate_event")

    def test_signed_dispute_webhook_revokes_download(self):
        token = self._fulfill()
        dispute_obj = {
            "id": "dp_test_1",
            "object": "dispute",
            "metadata": {"session_id": self.order["session_id"]},
        }
        raw, sig = signed_event(
            self.config.webhook_secret,
            event_id="evt_dispute_1",
            event_type="charge.dispute.created",
            obj=dispute_obj,
        )
        self.assertEqual(self.store.receive_webhook(raw, sig), "revoked")
        with self.assertRaises(CheckoutError):
            self.store.download(token)

    def test_expired_token_ttl_denies_download(self):
        token = self._fulfill()
        with self.store.db() as db:
            db.execute(
                "UPDATE entitlements SET expires_at=? WHERE session_id=?",
                (int(time.time()) - 10, self.order["session_id"]),
            )
            db.commit()
        with self.assertRaises(CheckoutError) as ctx:
            self.store.download(token)
        self.assertIn("expired", str(ctx.exception).lower())

    def test_cross_account_token_denied(self):
        token_a = self._fulfill()
        # Second isolated store = second account boundary (separate SQLite + package).
        root_b = Path(self.tmp.name) / "acct-b"
        root_b.mkdir()
        package_b = root_b / "licensed.zip"
        package_b.write_bytes(b"other account package")
        config_b = Settings(
            secret_key="sk_test_testing_only",
            webhook_secret="whsec_testing_only",
            price_id="price_test_voiceledger",
            db_path=root_b / "orders.sqlite3",
            package_path=package_b,
            success_url="https://staging.example.com/complete",
            cancel_url="https://staging.example.com/cancel",
            max_downloads=1,
        )
        fake_b = FakeStripe(config_b)
        store_b = Commerce(config_b, fake_b)
        order_b = store_b.start_checkout("other@example.com", "business")
        fake_b.session["payment_status"] = "paid"
        fake_b.session["status"] = "complete"
        raw_b, sig_b = signed_event(
            config_b.webhook_secret,
            event_id="evt_b_paid",
            sid=order_b["session_id"],
        )
        self.assertEqual(store_b.receive_webhook(raw_b, sig_b), "queued_for_delivery")
        with store_b.db() as db:
            token_b = db.execute("SELECT token FROM delivery_outbox").fetchone()[0]
        with self.assertRaises(CheckoutError):
            store_b.download(token_a)
        with self.assertRaises(CheckoutError):
            self.store.download(token_b)
        self.assertEqual(store_b.download(token_b), b"other account package")

    def _order_id(self):
        with self.store.db() as db:
            return db.execute(
                "SELECT order_id FROM orders WHERE session_id=?",
                (self.order["session_id"],),
            ).fetchone()[0]

    def test_refund_webhook_finds_session_from_charge_metadata(self):
        token = self._fulfill()
        raw, sig = signed_event(
            self.config.webhook_secret,
            event_id="evt_refund_order_meta",
            event_type="charge.refunded",
            obj={
                "id": "ch_test_real_refund",
                "object": "charge",
                "payment_intent": "pi_test_unexpanded_refund",
                "metadata": {
                    "order_id": self._order_id(),
                    "sku": "voiceledger_pro",
                    "customer_use": "business",
                },
            },
        )
        self.assertEqual(self.store.receive_webhook(raw, sig), "revoked")
        with self.assertRaises(CheckoutError):
            self.store.download(token)
        self.assertEqual(self.store.receive_webhook(raw, sig), "duplicate_event")

    def test_dispute_webhook_finds_session_from_stored_payment_intent(self):
        self.fake.session["payment_intent"] = "pi_test_stored_dispute_1"
        token = self._fulfill()
        with self.store.db() as db:
            stored = db.execute(
                "SELECT payment_intent_id FROM orders WHERE session_id=?",
                (self.order["session_id"],),
            ).fetchone()[0]
        self.assertEqual(stored, "pi_test_stored_dispute_1")
        raw, sig = signed_event(
            self.config.webhook_secret,
            event_id="evt_dispute_pi",
            event_type="charge.dispute.created",
            obj={
                "id": "dp_test_real",
                "object": "dispute",
                "charge": "ch_test_real",
                "payment_intent": "pi_test_stored_dispute_1",
                "metadata": {},
            },
        )
        self.assertEqual(self.store.receive_webhook(raw, sig), "revoked")
        with self.assertRaises(CheckoutError):
            self.store.download(token)

    def test_dispute_webhook_reads_unexpanded_payment_intent(self):
        token = self._fulfill()
        order_id = self._order_id()

        def retrieve_payment_intent(payment_intent_id):
            self.assertEqual(payment_intent_id, "pi_test_remote_dispute_1")
            return {
                "id": payment_intent_id,
                "livemode": False,
                "metadata": {"order_id": order_id, "sku": "voiceledger_pro"},
            }

        self.fake.retrieve_payment_intent = retrieve_payment_intent
        raw, sig = signed_event(
            self.config.webhook_secret,
            event_id="evt_dispute_remote",
            event_type="charge.dispute.created",
            obj={
                "id": "dp_test_remote",
                "object": "dispute",
                "payment_intent": "pi_test_remote_dispute_1",
                "metadata": {},
            },
        )
        self.assertEqual(self.store.receive_webhook(raw, sig), "revoked")
        with self.assertRaises(CheckoutError):
            self.store.download(token)

    def test_unmapped_revocation_does_not_stick(self):
        self._fulfill()
        raw, sig = signed_event(
            self.config.webhook_secret,
            event_id="evt_refund_unknown",
            event_type="charge.refunded",
            obj={"id": "ch_unknown", "object": "charge", "payment_intent": "pi_unknown_value", "metadata": {}},
        )
        with self.assertRaises(CheckoutError):
            self.store.receive_webhook(raw, sig)
        with self.store.db() as db:
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM webhook_events WHERE event_id=?",
                    ("evt_refund_unknown",),
                ).fetchone()
            )
            self.assertEqual(
                db.execute(
                    "SELECT state FROM orders WHERE session_id=?",
                    (self.order["session_id"],),
                ).fetchone()[0],
                "paid",
            )

    def test_failed_hosted_revoke_stays_retryable(self):
        token = self._fulfill()

        class FailHosted:
            def revoke(self, session_id, reason, now):
                raise DeliveryError("D1 query failed (500).")

        self.store.hosted = FailHosted()
        raw, sig = signed_event(
            self.config.webhook_secret,
            event_id="evt_revoke_fail",
            event_type="charge.refunded",
            obj={
                "id": "ch_fail",
                "object": "charge",
                "metadata": {"checkout_session_id": self.order["session_id"]},
            },
        )
        with self.assertRaises(CheckoutError):
            self.store.receive_webhook(raw, sig)
        with self.store.db() as db:
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM webhook_events WHERE event_id=?",
                    ("evt_revoke_fail",),
                ).fetchone()
            )
            self.assertEqual(
                db.execute(
                    "SELECT state FROM orders WHERE session_id=?",
                    (self.order["session_id"],),
                ).fetchone()[0],
                "paid",
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0], 1)
        self.store.hosted = None
        self.assertEqual(self.store.receive_webhook(raw, sig), "revoked")
        with self.assertRaises(CheckoutError):
            self.store.download(token)

    def test_late_refund_webhook_keeps_entitlement(self):
        self._fulfill()
        paid_at = 1_700_000_000
        late = paid_at + 15 * 24 * 3600
        with self.store.db() as db:
            db.execute(
                "UPDATE orders SET paid_at=? WHERE session_id=?",
                (paid_at, self.order["session_id"]),
            )
            db.commit()
            token = db.execute("SELECT token FROM delivery_outbox").fetchone()[0]
        with self.assertRaises(CheckoutError) as ctx:
            self.store.revoke_entitlement(self.order["session_id"], "refund", now=late)
        self.assertIn("window", str(ctx.exception).lower())
        raw, sig = signed_event(
            self.config.webhook_secret,
            event_id="evt_late_refund",
            event_type="charge.refunded",
            ts=late,
            obj={
                "id": "ch_late",
                "object": "charge",
                "metadata": {"checkout_session_id": self.order["session_id"]},
            },
        )
        self.assertEqual(self.store.receive_webhook(raw, sig, now=late), "refund_window_closed")
        self.assertEqual(self.store.receive_webhook(raw, sig, now=late), "duplicate_event")
        with self.store.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT state FROM orders WHERE session_id=?",
                    (self.order["session_id"],),
                ).fetchone()[0],
                "paid",
            )
            self.assertEqual(db.execute("SELECT token FROM delivery_outbox").fetchone()[0], token)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0], 1)
        self.assertEqual(self.store.download(token), b"fake licensed ZIP for local tests only")
        raw_d, sig_d = signed_event(
            self.config.webhook_secret,
            event_id="evt_late_dispute",
            event_type="charge.dispute.created",
            ts=late,
            obj={
                "id": "dp_late",
                "object": "dispute",
                "metadata": {"session_id": self.order["session_id"]},
            },
        )
        self.assertEqual(self.store.receive_webhook(raw_d, sig_d, now=late), "revoked")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT token FROM delivery_outbox").fetchone()[0], "")


if __name__ == "__main__":
    unittest.main()
