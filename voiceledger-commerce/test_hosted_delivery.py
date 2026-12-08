"""Hosted R2 and D1 delivery tests. No network calls and no live credentials."""
import hashlib
import json
import os
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import api
from flow import CheckoutError, Commerce, Settings
from staging_delivery import RESERVED_BUCKETS, DeliveryError, reject_remote_bucket
from staging_runtime import (
    CLOUD_ENV,
    PACKAGE_OBJECTS,
    HostedDelivery,
    cloud_delivery_status,
    require_cloud_credentials,
)
from test_flow import FakeStripe, signed_event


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
        self.events = []

    def query(self, sql, params=None):
        params = list(params or [])
        text = " ".join(sql.split()).lower()
        if text.startswith("insert") and "delivery_events" in text:
            keys = (
                "event_id", "sku", "session_id", "entitlement_id", "event_type", "detail", "created_at",
            )
            self.events.append(dict(zip(keys, params)))
            return d1([])
        if text.startswith("insert"):
            keys = (
                "entitlement_id", "sku", "session_id", "email", "version", "purchased_at",
                "support_until", "refund_until", "state", "token_hash",
            )
            self.rows.append(dict(zip(keys, params)))
            return d1([])
        if text.startswith("update"):
            if "token_hash = ?" in text and "state = ?" in text:
                state, token_hash, session_id, sku = params
                for row in self.rows:
                    if row["session_id"] == session_id and row["sku"] == sku:
                        row["state"] = state
                        row["token_hash"] = token_hash
            elif "token_hash = ?" in text:
                token_hash, session_id, sku = params
                for row in self.rows:
                    if row["session_id"] == session_id and row["sku"] == sku:
                        row["token_hash"] = token_hash
            else:
                state, session_id, sku = params
                for row in self.rows:
                    if row["session_id"] == session_id and row["sku"] == sku:
                        row["state"] = state
            return d1([])
        if not text.startswith("select"):
            raise AssertionError(text)
        if "token_hash = ?" in text and text.count("?") == 2:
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


class HostedDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, cloud_env(), clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.memory = MemoryEntitlements()
        self.payload = b"PK voiceledger hosted package"
        self.fetch = ObjectFetch(self.payload)
        digest = hashlib.sha256(self.payload).hexdigest()
        self.package = patch.dict(
            PACKAGE_OBJECTS["voiceledger_pro"],
            {"sha256": digest, "size_bytes": len(self.payload)},
        )
        self.package.start()
        self.addCleanup(self.package.stop)
        self.other_payload = b"PK cfss hosted package"
        self.other = patch.dict(
            PACKAGE_OBJECTS["cfss_budget_copilot"],
            {"sha256": hashlib.sha256(self.other_payload).hexdigest(), "size_bytes": len(self.other_payload)},
        )
        self.other.start()
        self.addCleanup(self.other.stop)
        self.store = HostedDelivery("voiceledger_pro", query=self.memory.query, fetch_object=self.fetch)
        self.cfss = HostedDelivery(
            "cfss_budget_copilot", query=self.memory.query, fetch_object=ObjectFetch(self.other_payload),
        )
        self.now = 1_764_720_000
        self.token = "voiceledger-hosted-token-0123456789abcd"
        self.saved = self.store.persist(
            session_id="cs_test_voiceledger_hosted_1",
            email="buyer@example.com",
            token=self.token,
            now=self.now,
        )

    def test_requires_all_seven_credentials_and_rejects_partial_configuration(self):
        self.assertEqual(len(CLOUD_ENV), 7)
        self.assertEqual(cloud_delivery_status(), "ready")
        require_cloud_credentials()
        with patch.dict(os.environ, {"SOFTWARE_DELIVERY_D1_API_TOKEN": ""}, clear=False):
            self.assertEqual(cloud_delivery_status(), "incomplete")
            with self.assertRaises(DeliveryError):
                HostedDelivery("voiceledger_pro", query=self.memory.query, fetch_object=self.fetch)
        for bucket in RESERVED_BUCKETS:
            with self.assertRaises(DeliveryError):
                reject_remote_bucket(bucket)

    def test_package_delivery_persists_and_isolates_products(self):
        self.assertEqual(self.saved["commercial_sale"], "BLOCKED")
        self.assertEqual(self.saved["sku"], "voiceledger_pro")
        self.assertEqual(self.store.deliver(self.token), self.payload)
        self.assertEqual(self.fetch.keys, ["voiceledger-pro/1.7.0-rc.1.zip"])
        event_types = [event["event_type"] for event in self.memory.events]
        self.assertIn("entitlement_persisted", event_types)
        self.assertIn("package_delivered", event_types)
        for event in self.memory.events:
            self.assertNotIn(self.token, json.dumps(event))
        other_token = "cfss-hosted-token-0123456789abcdefextra"
        self.cfss.persist(
            session_id="cs_test_cfss_hosted_1",
            email="buyer@example.com",
            token=other_token,
            now=self.now,
        )
        before = len(self.fetch.keys)
        with self.assertRaises(DeliveryError):
            self.store.deliver(other_token)
        self.assertEqual(len(self.fetch.keys), before)
        self.assertEqual(self.cfss.deliver(other_token), self.other_payload)
        self.fetch.payload = b"tampered"
        with self.assertRaises(DeliveryError):
            self.store.deliver(self.token)

    def test_refund_window_and_chargeback_leave_the_other_product_unchanged(self):
        other_token = "cfss-hosted-token-0123456789abcdefextra"
        self.cfss.persist(
            session_id="cs_test_cfss_hosted_1",
            email="buyer@example.com",
            token=other_token,
            now=self.now,
        )
        with self.assertRaises(DeliveryError):
            self.store.revoke("cs_test_voiceledger_hosted_1", "refund", self.now + 15 * 24 * 3600)
        self.assertEqual(self.store.deliver(self.token), self.payload)
        self.assertEqual(self.store.revoke("cs_test_voiceledger_hosted_1", "chargeback", self.now + 15 * 24 * 3600), "revoked")
        with self.assertRaises(DeliveryError):
            self.store.deliver(self.token)
        self.assertEqual(self.cfss.deliver(other_token), self.other_payload)
        states = {row["sku"]: row["state"] for row in self.memory.rows}
        self.assertEqual(states["voiceledger_pro"], "revoked")
        self.assertEqual(states["cfss_budget_copilot"], "active")


class HostedCheckoutPathTests(unittest.TestCase):
    def test_checkout_stays_disabled_and_fulfillment_uses_the_private_runtime(self):
        env = cloud_env()
        env["VL_CHECKOUT_MODE"] = "disabled"
        with patch.dict(os.environ, env, clear=False):
            client = TestClient(api.app)
            health = client.get("/health")
            denied = client.post(
                "/api/voiceledger/checkout",
                json={"email": "buyer@example.com", "customer_use": "business"},
            )
        self.assertEqual(health.status_code, 200)
        self.assertFalse(health.json()["checkout_enabled"])
        self.assertFalse(health.json()["production_checkout"])
        self.assertEqual(health.json()["commercial_sale"], "BLOCKED")
        self.assertFalse(health.json()["values_exposed"])
        self.assertEqual(health.json()["cloud_delivery"], "ready")
        self.assertTrue(health.json()["cloud_delivery_binding_ok"])
        self.assertEqual(denied.status_code, 503)

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            package = root / "local.zip"
            package.write_bytes(b"local sqlite package")
            settings = Settings(
                secret_key="sk_test_testing_only",
                webhook_secret="whsec_testing_only",
                price_id="price_test_voiceledger",
                db_path=root / "orders.sqlite3",
                package_path=package,
                success_url="https://staging.example.com/complete",
                cancel_url="https://staging.example.com/cancel",
            )
            payload = b"PK private hosted voiceledger"
            memory = MemoryEntitlements()
            fetch = ObjectFetch(payload)
            with patch.dict(os.environ, cloud_env(), clear=False):
                with patch.dict(
                    PACKAGE_OBJECTS["voiceledger_pro"],
                    {"sha256": hashlib.sha256(payload).hexdigest(), "size_bytes": len(payload)},
                ):
                    hosted = HostedDelivery("voiceledger_pro", query=memory.query, fetch_object=fetch)
                    fake = FakeStripe(settings)
                    commerce = Commerce(settings, fake, hosted=hosted)
                    commerce.start_checkout("buyer@example.com", "business")
                    fake.session["payment_status"] = "paid"
                    fake.session["status"] = "complete"
                    raw, header = signed_event(settings.webhook_secret)
                    self.assertEqual(commerce.receive_webhook(raw, header), "queued_for_delivery")
                    with commerce.db() as db:
                        token = db.execute("SELECT token FROM delivery_outbox").fetchone()["token"]
                    self.assertEqual(commerce.download(token), payload)
                    self.assertNotEqual(payload, package.read_bytes())
                    with self.assertRaises(CheckoutError):
                        commerce.download("not-a-real-delivery-token-0123456789")
                    with self.assertRaises(CheckoutError):
                        commerce.revoke_entitlement(
                            fake.session["id"], "refund", now=1_800_000_000,
                        )
                    self.assertEqual(
                        commerce.revoke_entitlement(fake.session["id"], "chargeback", now=1_800_000_000),
                        "revoked",
                    )
                    with self.assertRaises(CheckoutError):
                        commerce.download(token)

    def test_cloud_configuration_requires_durable_database_not_tempfile(self):
        env = cloud_env()
        with tempfile.TemporaryDirectory() as folder:
            durable = str(Path(folder) / "orders.sqlite3")
            env.update({
                "VL_CHECKOUT_MODE": "test",
                "VL_STRIPE_TEST_SECRET": "sk_test_testing_only",
                "VL_STRIPE_WEBHOOK_SECRET": "whsec_testing_only",
                "VL_STRIPE_TEST_PRICE_ID": "price_test_voiceledger",
                "VL_CHECKOUT_SUCCESS_URL": "https://staging.example.com/complete",
                "VL_CHECKOUT_CANCEL_URL": "https://staging.example.com/cancel",
                "VL_DATABASE_PATH": durable,
            })
            with patch.dict(os.environ, env, clear=True):
                settings = Settings.from_env()
                self.assertEqual(settings.mode, "test")
                self.assertEqual(str(settings.db_path), durable)
                commerce = Commerce(settings, FakeStripe(settings))
                self.assertEqual(commerce.hosted.sku, "voiceledger_pro")
            ephemeral = dict(env)
            ephemeral["VL_DATABASE_PATH"] = str(
                Path(tempfile.gettempdir()) / "voiceledger-commerce-staging.sqlite3"
            )
            with patch.dict(os.environ, ephemeral, clear=True):
                with self.assertRaises(CheckoutError):
                    Settings.from_env()
            missing = dict(env)
            missing.pop("VL_DATABASE_PATH", None)
            with patch.dict(os.environ, missing, clear=True):
                with self.assertRaises(CheckoutError):
                    Settings.from_env()
            partial = dict(env)
            partial["SOFTWARE_DELIVERY_D1_API_TOKEN"] = ""
            with patch.dict(os.environ, partial, clear=True):
                with self.assertRaises(CheckoutError):
                    Settings.from_env()

    def test_dual_write_resume_and_hosted_token_rotation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            settings = Settings(
                secret_key="sk_test_testing_only",
                webhook_secret="whsec_testing_only",
                price_id="price_test_voiceledger",
                db_path=root / "orders.sqlite3",
                package_path=root / "unused.zip",
                success_url="https://staging.example.com/complete",
                cancel_url="https://staging.example.com/cancel",
            )
            payload = b"PK private hosted voiceledger"
            memory = MemoryEntitlements()
            fetch = ObjectFetch(payload)
            with patch.dict(os.environ, cloud_env(), clear=False):
                with patch.dict(
                    PACKAGE_OBJECTS["voiceledger_pro"],
                    {"sha256": hashlib.sha256(payload).hexdigest(), "size_bytes": len(payload)},
                ):
                    hosted = HostedDelivery("voiceledger_pro", query=memory.query, fetch_object=fetch)
                    fake = FakeStripe(settings)
                    commerce = Commerce(settings, fake, hosted=hosted)
                    commerce.start_checkout("buyer@example.com", "business")
                    fake.session["payment_status"] = "paid"
                    fake.session["status"] = "complete"
                    # Simulate prior D1 persist with no local entitlement yet.
                    prior = secrets.token_urlsafe(32)
                    hosted.persist(
                        session_id=fake.session["id"],
                        email="buyer@example.com",
                        token=prior,
                        now=1_700_000_000,
                    )
                    raw, header = signed_event(settings.webhook_secret)
                    self.assertEqual(commerce.receive_webhook(raw, header), "queued_for_delivery")
                    with commerce.db() as db:
                        outbox = db.execute("SELECT token,state FROM delivery_outbox").fetchone()
                        self.assertEqual(outbox["state"], "needs_operator_recovery")
                        self.assertEqual(outbox["token"], "")
                    from recovery import recover_delivery
                    self.assertEqual(
                        recover_delivery(
                            commerce,
                            fake.session["id"],
                            "buyer@example.com",
                            review_reference="hosted_recover_001",
                        ),
                        "queued_for_private_operator_delivery",
                    )
                    with commerce.db() as db:
                        token = db.execute("SELECT token FROM delivery_outbox").fetchone()["token"]
                    issued_hash = next(
                        row["token_hash"]
                        for row in memory.rows
                        if row["session_id"] == fake.session["id"]
                    )
                    self.assertEqual(
                        recover_delivery(
                            commerce,
                            fake.session["id"],
                            "buyer@example.com",
                            review_reference="hosted_recover_001",
                        ),
                        "already_reviewed",
                    )
                    self.assertEqual(
                        next(
                            row["token_hash"]
                            for row in memory.rows
                            if row["session_id"] == fake.session["id"]
                        ),
                        issued_hash,
                    )
                    with commerce.db() as db:
                        self.assertEqual(
                            db.execute("SELECT token FROM delivery_outbox").fetchone()["token"],
                            token,
                        )
                    self.assertEqual(commerce.download(token), payload)
                    with self.assertRaises(CheckoutError):
                        commerce.download(prior)


if __name__ == "__main__":
    unittest.main()
