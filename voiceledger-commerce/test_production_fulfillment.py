"""Integrated production entry point tests with isolated SQLite and synthetic Stripe."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import hmac
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import production_api
from production_fulfillment import MAX_DOWNLOADS, ProductionFulfillment, PurchaseUnavailable
from production_payment import CATALOG
from production_runtime import ProductionSettings
from sandbox_policy import PolicyError
import test_production_payment as payment_fixtures


class FakeStripe:
    def __init__(self, fixtures):
        self.fixtures = fixtures
        self.session = None
        self.checkout_requests = []
        self.capture_requests = []
        self.charge = None

    def request(self, path, *, params=None, idempotency=None):
        variant = CATALOG["business"]
        if path.startswith("tax/registrations/"):
            return deepcopy(self.fixtures.registration)
        if path == "prices/" + variant.price:
            return deepcopy(self.fixtures.price)
        if path == "products/" + variant.product:
            return deepcopy(self.fixtures.product)
        if path == "checkout/sessions":
            self.checkout_requests.append((params, idempotency))
            if self.session is None:
                self.session = self.fixtures.session()
                self.session.update(status="open", client_reference_id=params["client_reference_id"])
                for target in (self.session, self.session["payment_intent"]):
                    target["metadata"]["order_id"] = params["client_reference_id"]
            return {**deepcopy(self.session), "url": "https://checkout.stripe.com/c/pay/cs_live_fixture"}
        if path == "payment_intents/pi_fixture/capture":
            self.capture_requests.append((params, idempotency))
            total = params["amount_to_capture"]
            self.charge = {
                "id": "ch_fixture", "payment_intent": "pi_fixture", "livemode": True,
                "status": "succeeded", "currency": "usd", "amount": total,
                "amount_captured": total, "captured": True, "paid": True,
                "refunded": False, "amount_refunded": 0, "disputed": False,
            }
            self.session["payment_status"] = "paid"
            self.session["payment_intent"].update(
                status="succeeded", amount_received=total, amount_capturable=0,
                latest_charge=self.charge,
            )
            return deepcopy(self.session["payment_intent"])
        if path == "charges/ch_fixture":
            return deepcopy(self.charge)
        raise AssertionError(f"Unexpected Stripe call: {path}")

    def retrieve(self, session_id):
        if self.session is None or session_id != self.session["id"]:
            raise AssertionError("Unexpected session read")
        return deepcopy(self.session)


class ProductionFulfillmentTest(unittest.TestCase):
    ORIGIN = "https://voiceledger.example.test"
    CODE = "bc" * 32

    def setUp(self):
        self.fixtures = payment_fixtures.ProductionPaymentTests()
        self.fixtures.setUp()
        self.fixtures.registration["id"] = "taxreg_fixture"
        self.stripe = FakeStripe(self.fixtures)
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.package = Path(self.temp.name) / "private.zip"
        self.package.write_bytes(b"private approved package")
        self.settings = ProductionSettings(
            stripe_key="sk_live_fixture", signing_secret="whsec_fixture",
            tax_registration="taxreg_fixture", d1_account="a" * 32,
            d1_database="12345678-abcd-1234-5678-123456789abc", d1_token="d1_fixture",
            origin=self.ORIGIN, package_file=self.package,
            package_hash=sha256(self.package.read_bytes()).hexdigest(), package_version="1.7.0-rc.1",
        )
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(Path(__file__).with_name("production-schema.sql").read_text())
        self.enabled = True
        self.now = self.fixtures.start
        self.store = self.new_store()

    def query(self, sql, params):
        with self.db:
            return [dict(row) for row in self.db.execute(sql, params).fetchall()]

    def new_store(self):
        return ProductionFulfillment(self.settings, stripe=self.stripe, query=self.query,
                                     now=lambda: self.now, sales_enabled=lambda: self.enabled)

    def sign(self, event, obj, livemode=True):
        raw = json.dumps({"id": "evt_fixture", "type": event, "livemode": livemode, "data": {"object": obj}}).encode()
        ts = int(time.time())
        signature = hmac.new(self.settings.signing_secret.encode(), str(ts).encode() + b"." + raw, sha256)
        return raw, f"t={ts},v1={signature.hexdigest()}"

    def begin(self):
        url = self.store.begin(code=self.CODE, email="buyer@example.test", use="business")
        self.stripe.session["status"] = "complete"
        return url

    def finish(self):
        return self.store.receive(*self.sign("checkout.session.completed", self.stripe.session))

    def test_authenticated_order_capture_download_recovery_and_refund(self):
        self.assertTrue(self.begin().startswith("https://checkout.stripe.com/"))
        self.assertEqual(self.store.purchase(self.CODE), {"status": "pending"})
        with self.assertRaises(PurchaseUnavailable):
            self.store.download(self.CODE)
        self.assertEqual(self.finish(), "fulfilled")
        self.assertEqual(self.finish(), "fulfilled")
        self.assertEqual(len(self.stripe.capture_requests), 1)
        self.store = self.new_store()
        self.enabled = False
        license_record = self.store.purchase(self.CODE)["license"]
        for _ in range(MAX_DOWNLOADS):
            self.assertEqual(self.store.download(self.CODE), self.package.read_bytes())
        with self.assertRaises(PurchaseUnavailable):
            self.store.download(self.CODE)
        code = self.store.replace_recovery("cs_live_fixture", "buyer@example.test", "case_0001")
        with self.assertRaises(PurchaseUnavailable):
            self.store.purchase(self.CODE)
        self.assertEqual(self.store.purchase(code)["license"], license_record)
        self.assertEqual(self.store.purchase(code)["downloads_remaining"], MAX_DOWNLOADS)
        self.stripe.charge.update(refunded=True, amount_refunded=self.stripe.charge["amount"])
        refund = self.sign("charge.refunded", self.stripe.charge)
        self.assertEqual(self.store.receive(*refund), "revoked")
        self.assertEqual(self.store.receive(*refund), "revoked")
        self.assertEqual(self.finish(), "revoked")
        self.assertEqual(self.store.purchase(code), {"status": "revoked"})

    def test_no_capture_when_billing_region_or_package_is_invalid(self):
        self.begin()
        self.stripe.session["customer_details"]["address"]["state"] = "WI"
        with self.assertRaises(PolicyError):
            self.finish()
        self.stripe.session["customer_details"]["address"]["state"] = "MN"
        self.package.write_bytes(b"tampered")
        with self.assertRaises(RuntimeError):
            self.finish()
        self.assertEqual(self.stripe.capture_requests, [])
        self.assertEqual(self.store.purchase(self.CODE), {"status": "pending"})

    def test_capture_event_resumes_order_if_worker_stops_after_stripe(self):
        self.begin()
        complete = self.sign("checkout.session.completed", self.stripe.session)
        query = self.store.query

        def fail_at_fulfillment(sql, params):
            if "SET state='paid'" in sql:
                raise RuntimeError("database temporarily unavailable")
            return query(sql, params)

        self.store.query = fail_at_fulfillment
        with self.assertRaises(RuntimeError):
            self.store.receive(*complete)
        self.assertEqual(len(self.stripe.capture_requests), 1)
        self.store = self.new_store()
        self.assertEqual(self.store.receive(*self.sign(
            "payment_intent.succeeded", self.stripe.session["payment_intent"]
        )), "fulfilled")
        self.assertEqual(self.store.purchase(self.CODE)["status"], "paid")
        self.assertEqual(len(self.stripe.capture_requests), 1)

    def test_http_endpoint_stays_closed_and_does_not_echo_customer_codes(self):
        self.enabled = False
        headers = {"Origin": self.ORIGIN}
        body = {"recovery_code": self.CODE, "email": "buyer@example.test", "customer_use": "business"}
        with patch.object(production_api, "service", return_value=self.store), TestClient(production_api.app) as client:
            self.assertFalse(client.get("/health").json()["checkout_enabled"])
            page = client.get("/checkout")
            self.assertNotIn("Staging access code", page.text)
            self.assertIn("checkout is currently closed", page.text)
            self.assertEqual(client.post("/api/voiceledger/customer/checkout", json=body, headers=headers).status_code, 503)
            self.assertEqual(client.post("/api/voiceledger/customer/checkout", json=body).status_code, 403)
            response = client.post("/api/voiceledger/customer/purchase", json={"recovery_code": "private-value"}, headers=headers)
            self.assertEqual(response.status_code, 422)
            self.assertNotIn("private-value", response.text)
            self.assertEqual(self.stripe.checkout_requests, [])

    def test_production_rejects_test_d1_and_stripe_bindings(self):
        from staging_runtime import DEFAULT_DATABASE_ID
        for values in ({"stripe_key": "sk_test_fixture"}, {"d1_database": DEFAULT_DATABASE_ID}):
            with self.subTest(values=values), self.assertRaises(RuntimeError):
                replace(self.settings, **values).validate()
