"""Hosted R2 and D1 delivery tests for CFSS. No network calls and no live credentials."""
import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from checkout import Checkout, CheckoutError
from staging_delivery import RESERVED_BUCKETS, DeliveryError, reject_remote_bucket
from staging_runtime import CLOUD_ENV, PACKAGE_OBJECTS, HostedDelivery, cloud_delivery_status


def cloud_env():
    return {
        "SOFTWARE_DELIVERY_R2_ACCESS_KEY_ID": "A" * 32,
        "SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY": "B" * 64,
        "SOFTWARE_DELIVERY_R2_ENDPOINT": "https://57e1b0605e486e74e990e23fbf815276.r2.cloudflarestorage.com",
        "SOFTWARE_DELIVERY_R2_BUCKET": "amicor-software-delivery",
        "SOFTWARE_DELIVERY_D1_ACCOUNT_ID": "57e1b0605e486e74e990e23fbf815276",
        "SOFTWARE_DELIVERY_D1_DATABASE_ID": "eafd86a8-3200-4b7d-b740-a0af4217c24e",
        "SOFTWARE_DELIVERY_D1_API_TOKEN": "cfut_" + ("C" * 40),
    }


def d1(rows):
    return {"success": True, "result": [{"results": rows, "success": True}]}


class MemoryEntitlements:
    def __init__(self):
        self.rows = []

    def query(self, sql, params=None):
        params = list(params or [])
        text = " ".join(sql.split()).lower()
        if text.startswith("insert"):
            keys = (
                "entitlement_id", "sku", "session_id", "email", "version", "purchased_at",
                "support_until", "refund_until", "state", "token_hash",
            )
            self.rows.append(dict(zip(keys, params)))
            return d1([])
        if text.startswith("update"):
            state, session_id, sku = params
            for row in self.rows:
                if row["session_id"] == session_id and row["sku"] == sku:
                    row["state"] = state
            return d1([])
        if not text.startswith("select"):
            raise AssertionError(text)
        if "token_hash = ?" in text:
            token_hash, sku = params
            matched = [row for row in self.rows if row["token_hash"] == token_hash and row["sku"] == sku]
        elif "and sku = ?" in text:
            session_id, sku = params
            matched = [row for row in self.rows if row["session_id"] == session_id and row["sku"] == sku]
        else:
            matched = [row for row in self.rows if row["session_id"] == params[0]]
        return d1(matched)


class ObjectFetch:
    def __init__(self, payload):
        self.payload = payload
        self.keys = []

    def __call__(self, key):
        self.keys.append(key)
        return self.payload


class Gateway:
    def __init__(self):
        self.session = None

    def create(self, email, order_id, customer_use):
        self.session = {
            "id": "cs_test_cfss_hosted_1", "livemode": False, "status": "open",
            "payment_status": "unpaid", "mode": "payment", "currency": "usd",
            "client_reference_id": order_id,
            "customer_details": {"email": email, "address": {"country": "US", "state": "MN", "postal_code": "55411"}},
            "metadata": {"sku": "cfss_budget_copilot", "order_id": order_id, "customer_use": customer_use},
            "automatic_tax": {"enabled": True, "status": "complete"},
            "line_items": {"has_more": False, "data": [{
                "quantity": 1, "amount_subtotal": 19900, "amount_tax": 0, "amount_total": 19900,
                "price": {
                    "id": "price_1UikdCBCDlIbm4gmvxRofmdO", "product": "prod_VkF76eTNTXftWn", "livemode": False,
                    "currency": "usd", "type": "one_time", "tax_behavior": "exclusive", "unit_amount": 19900,
                },
            }]},
            "total_details": {"amount_tax": 0, "amount_discount": 0, "amount_shipping": 0},
            "amount_subtotal": 19900, "amount_total": 19900,
            "url": "https://checkout.stripe.com/c/pay/cs_test_cfss_hosted_1",
        }
        return self.session

    def retrieve(self, session_id):
        if self.session is None or session_id != self.session["id"]:
            raise CheckoutError("Unknown session")
        return self.session


class CfssHostedDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, cloud_env(), clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.memory = MemoryEntitlements()
        self.payload = b"PK cfss hosted package"
        self.other_payload = b"PK voiceledger hosted package"
        self.fetch = ObjectFetch(self.payload)
        self.package = patch.dict(
            PACKAGE_OBJECTS["cfss_budget_copilot"],
            {"sha256": hashlib.sha256(self.payload).hexdigest(), "size_bytes": len(self.payload)},
        )
        self.other = patch.dict(
            PACKAGE_OBJECTS["voiceledger_pro"],
            {"sha256": hashlib.sha256(self.other_payload).hexdigest(), "size_bytes": len(self.other_payload)},
        )
        self.package.start()
        self.other.start()
        self.addCleanup(self.package.stop)
        self.addCleanup(self.other.stop)
        self.store = HostedDelivery("cfss_budget_copilot", query=self.memory.query, fetch_object=self.fetch)
        self.voice = HostedDelivery(
            "voiceledger_pro", query=self.memory.query, fetch_object=ObjectFetch(self.other_payload),
        )
        self.now = 1_764_720_000
        self.token = "cfss-hosted-token-0123456789abcdefextra"

    def seed(self):
        self.store.persist(
            session_id="cs_test_cfss_direct_1", email="buyer@example.com", token=self.token, now=self.now,
        )

    def test_requires_all_seven_credentials(self):
        self.seed()
        self.assertEqual(len(CLOUD_ENV), 7)
        self.assertEqual(cloud_delivery_status(), "ready")
        with patch.dict(os.environ, {"SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY": ""}, clear=False):
            self.assertEqual(cloud_delivery_status(), "incomplete")
            with self.assertRaises(DeliveryError):
                HostedDelivery("cfss_budget_copilot", query=self.memory.query, fetch_object=self.fetch)
            with tempfile.TemporaryDirectory() as folder:
                with self.assertRaises(CheckoutError):
                    Checkout(
                        secret_key="sk_test_testing_only", webhook_secret="whsec_testing_only",
                        db_path=Path(folder) / "orders.sqlite3", package_path=Path(folder) / "local.zip",
                        gateway=Gateway(),
                    )
        for bucket in RESERVED_BUCKETS:
            with self.assertRaises(DeliveryError):
                reject_remote_bucket(bucket)

    def test_package_persistence_isolation_refund_and_chargeback(self):
        self.seed()
        self.assertEqual(self.store.deliver(self.token), self.payload)
        self.assertEqual(self.fetch.keys, ["cfss-budget-copilot/1.4.0-rc.1.zip"])
        voice_token = "voiceledger-hosted-token-0123456789abcd"
        self.voice.persist(
            session_id="cs_test_voiceledger_hosted_1", email="buyer@example.com", token=voice_token, now=self.now,
        )
        before = len(self.fetch.keys)
        with self.assertRaises(DeliveryError):
            self.store.deliver(voice_token)
        self.assertEqual(len(self.fetch.keys), before)
        with self.assertRaises(DeliveryError):
            self.store.revoke("cs_test_cfss_direct_1", "refund", self.now + 15 * 24 * 3600)
        self.assertEqual(
            self.store.revoke("cs_test_cfss_direct_1", "chargeback", self.now + 15 * 24 * 3600),
            "revoked",
        )
        with self.assertRaises(DeliveryError):
            self.store.deliver(self.token)
        self.assertEqual(self.voice.deliver(voice_token), self.other_payload)
        states = {row["sku"]: row["state"] for row in self.memory.rows}
        self.assertEqual(states["cfss_budget_copilot"], "revoked")
        self.assertEqual(states["voiceledger_pro"], "active")

    def test_checkout_path_uses_private_delivery_and_stays_disabled(self):
        self.assertFalse(self.store is None)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            local = root / "local.zip"
            local.write_bytes(b"local cfss package")
            gateway = Gateway()
            checkout = Checkout(
                secret_key="sk_test_testing_only", webhook_secret="whsec_testing_only",
                db_path=root / "orders.sqlite3", package_path=local, gateway=gateway, hosted=self.store,
            )
            status = checkout.hosted_status()
            self.assertFalse(status["checkout_enabled"])
            self.assertFalse(status["production_checkout"])
            self.assertFalse(status["sales_enabled"])
            self.assertEqual(status["sku"], "cfss_budget_copilot")
            started = checkout.start("buyer@example.com", "business")
            self.assertFalse(started["sales_enabled"])
            gateway.session["payment_status"] = "paid"
            gateway.session["status"] = "complete"
            raw = json.dumps({
                "id": "evt_cfss_hosted", "type": "checkout.session.completed", "livemode": False,
                "data": {"object": {"id": gateway.session["id"]}},
            }).encode()
            stamp = str(int(time.time()))
            digest = hmac.new(b"whsec_testing_only", stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
            self.assertEqual(checkout.receive(raw, "t=" + stamp + ",v1=" + digest), "queued_for_delivery")
            with checkout.db() as db:
                token = db.execute("SELECT token FROM delivery_outbox").fetchone()["token"]
            self.assertEqual(checkout.download(token), self.payload)
            self.assertNotEqual(self.payload, local.read_bytes())
            with self.assertRaises(CheckoutError):
                checkout.download("missing-delivery-token-0123456789abcd")
            with self.assertRaises(CheckoutError):
                checkout.revoke(gateway.session["id"], "refund", now=2_000_000_000)
            self.assertEqual(checkout.revoke(gateway.session["id"], "chargeback", now=2_000_000_000), "revoked")
            with self.assertRaises(CheckoutError):
                checkout.download(token)


if __name__ == "__main__":
    unittest.main()
