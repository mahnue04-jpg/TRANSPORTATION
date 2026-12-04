import hashlib
import hmac
import json
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path

from checkout import REGISTRATION_EFFECTIVE, Checkout, CheckoutError
from sandbox_policy import VARIANTS


class Gateway:
    def __init__(self):
        self.sessions = {}
        self.n = 0

    def create(self, email, order_id, customer_use):
        self.n += 1
        variant = VARIANTS[customer_use]
        tax = 1796
        session = {
            "id": "cs_test_cfss_" + str(self.n), "livemode": False, "status": "open",
            "payment_status": "unpaid", "mode": "payment", "currency": "usd",
            "client_reference_id": order_id,
            "customer_details": {"email": email, "address": {"country": "US", "state": "MN", "postal_code": "55411"}},
            "metadata": {"sku": "cfss_budget_copilot", "order_id": order_id, "customer_use": customer_use},
            "automatic_tax": {"enabled": True, "status": "complete"},
            "line_items": {"has_more": False, "data": [{
                "quantity": 1, "amount_subtotal": 19900, "amount_tax": tax, "amount_total": 19900 + tax,
                "price": {"id": variant.price, "product": variant.product, "livemode": False, "currency": "usd",
                          "type": "one_time", "tax_behavior": "exclusive", "unit_amount": 19900},
            }]},
            "total_details": {"amount_tax": tax, "amount_discount": 0, "amount_shipping": 0},
            "amount_subtotal": 19900, "amount_total": 19900 + tax,
            "url": "https://checkout.stripe.com/c/pay/cs_test_cfss_" + str(self.n),
        }
        self.sessions[session["id"]] = session
        return session

    def retrieve(self, session_id):
        if session_id not in self.sessions:
            raise CheckoutError("Unknown session")
        return self.sessions[session_id]


def signed(secret, event_id, session_id):
    raw = json.dumps({"id": event_id, "type": "checkout.session.completed", "livemode": False,
                      "data": {"object": {"id": session_id}}}).encode()
    stamp = str(int(time.time()))
    digest = hmac.new(secret.encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return raw, "t=" + stamp + ",v1=" + digest


class CheckoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.package = root / "cfss.zip"
        self.package.write_bytes(b"fictional package")
        self.gateway = Gateway()
        self.secret = "whsec_testing_only"
        self.store = Checkout(
            secret_key="sk_test_testing_only", webhook_secret=self.secret,
            db_path=root / "orders.sqlite3", package_path=self.package, gateway=self.gateway,
        )

    def test_variants_declined_payment_download_refund_and_restart(self):
        self.assertEqual(REGISTRATION_EFFECTIVE, date(2027, 1, 1))
        with self.assertRaises(CheckoutError):
            self.store.start("buyer@example.test", "agency")
        business = self.store.start("buyer@example.test", "business")
        personal = self.store.start("buyer@example.test", "personal")
        self.assertNotEqual(business["session_id"], personal["session_id"])
        self.assertFalse(business["sales_enabled"])
        raw, sig = signed(self.secret, "evt_declined", business["session_id"])
        self.assertEqual(self.store.receive(raw, sig), "awaiting_payment")
        paid = self.gateway.sessions[business["session_id"]]
        paid["payment_status"] = "paid"
        paid["status"] = "complete"
        paid["customer_details"]["address"]["state"] = "WI"
        with self.assertRaises(CheckoutError):
            self.store.receive(raw, sig)
        paid["customer_details"]["address"]["state"] = "MN"
        self.assertEqual(self.store.receive(raw, sig), "queued_for_delivery")
        self.assertEqual(self.store.receive(raw, sig), "duplicate_event")
        with self.store.db() as db:
            token = db.execute("SELECT token FROM delivery_outbox WHERE session_id=?", (business["session_id"],)).fetchone()[0]
        restarted = Checkout(
            secret_key="sk_test_testing_only", webhook_secret=self.secret,
            db_path=self.store.db_path, package_path=self.package, gateway=self.gateway,
        )
        self.assertEqual(restarted.download(token), b"fictional package")
        with self.assertRaises(CheckoutError):
            restarted.download(token)
        self.assertEqual(restarted.revoke(business["session_id"], "refund"), "revoked")
        late, late_sig = signed(self.secret, "evt_late", business["session_id"])
        self.assertEqual(restarted.receive(late, late_sig), "blocked_order")

    def test_zero_tax_only_before_registration(self):
        order = self.store.start("buyer@example.test", "personal")
        paid = self.gateway.sessions[order["session_id"]]
        item = paid["line_items"]["data"][0]
        item.update(amount_tax=0, amount_total=19900)
        paid["total_details"]["amount_tax"] = 0
        paid["amount_total"] = 19900
        paid["payment_status"] = "paid"
        paid["status"] = "complete"
        raw, sig = signed(self.secret, "evt_zero", order["session_id"])
        self.store.today = lambda: date(2026, 12, 31)
        self.assertEqual(self.store.receive(raw, sig), "queued_for_delivery")
        self.store.today = lambda: date(2027, 1, 1)
        late, late_sig = signed(self.secret, "evt_zero_late", order["session_id"])
        with self.assertRaises(CheckoutError):
            self.store.receive(late, late_sig)

    def test_live_key_and_bad_signature(self):
        with self.assertRaises(CheckoutError):
            Checkout(secret_key="sk_live_no", webhook_secret=self.secret, db_path=self.store.db_path,
                     package_path=self.package, gateway=self.gateway)
        raw, _sig = signed(self.secret, "evt_bad", "cs_test_cfss_1")
        with self.assertRaises(CheckoutError):
            self.store.receive(raw, "t=1,v1=deadbeef")


if __name__ == "__main__":
    unittest.main()
