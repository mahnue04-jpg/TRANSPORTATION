"""Local SQLite translation of D1 REST result shape; never calls cloud."""
import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from datetime import date
from unittest.mock import patch

from fastapi.testclient import TestClient
import api
from flow import Settings, CheckoutError
from d1_commerce import D1Commerce
from test_flow import FakeStripe, signed_event

HERE=Path(__file__).parent
class FakeHosted:
    package={"key":"voiceledger-pro/1.7.0-rc.1.zip"}
    def deliver(self,token): return b"test"
    def fetch_verified_package(self): return b"test"

class D1Stripe(FakeStripe):
    def _request(self, method, path, params=None):
        if method == "GET" and path == "checkout/sessions" and params["payment_intent"] == "pi_test":
            return {"data": [self.session], "has_more": False}
        raise CheckoutError("Unexpected Stripe lookup")

class D1Tests(unittest.TestCase):
    recovery_code = "a3" * 32

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=sqlite3.connect(Path(self.temp.name)/"orders.db", check_same_thread=False)
        self.db.row_factory=sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript((HERE/"software-delivery-schema.sql").read_text())
        self.db.executescript((HERE/"d1-commerce-schema.sql").read_text())
        self.config=Settings(secret_key="sk_test_testing_only",webhook_secret="whsec_testing_only",price_id="price_test",db_path=Path("unused"),package_path=Path("unused"),success_url="https://example.com/success",cancel_url="https://example.com/cancel",max_downloads=1)
        self.gateway=D1Stripe(self.config)
        self.store=self.new_store()
        self.sid=self.store.start_checkout("test@example.invalid","personal",order_id=self.store.customer_order_id(self.recovery_code))["session_id"]
        self.gateway.session.update(status="complete",payment_status="paid")
        amount=self.gateway.session["amount_total"]
        self.gateway.session["payment_intent"]={"id":"pi_test","livemode":False,"status":"succeeded","currency":"usd","amount_received":amount,"latest_charge":{"id":"ch_test","livemode":False,"payment_intent":"pi_test","paid":True,"status":"succeeded","currency":"usd","amount":amount,"refunded":False,"amount_refunded":0,"disputed":False}}
    def tearDown(self):
        self.db.close()
        self.temp.cleanup()
    def query(self,sql,params):
        try:
            cur=self.db.execute(sql,params)
            rows=[dict(r) for r in cur.fetchall()]
            self.db.commit()
            return {"success":True,"result":[{"success":True,"results":rows}]}
        except Exception:
            self.db.rollback()
            raise
    def new_store(self):
        return D1Commerce(self.config,self.gateway,FakeHosted(),self.query,today=lambda:date(2026,12,7))
    def event(self,eid="evt_paid",kind="checkout.session.completed",**kwargs):
        return signed_event(self.config.webhook_secret,event_id=eid,sid=self.sid,event_type=kind,**kwargs)
    def complete(self,eid="evt_paid"):
        return self.store.receive_webhook(*self.event(eid))
    def test_durable_event_duplicate_and_restart(self):
        self.assertEqual(self.complete(),"queued_for_delivery")
        self.store=self.new_store()
        self.assertEqual(self.complete(),"duplicate_event")
        self.complete("evt_another")
        self.assertEqual(self.store.status(self.sid)["outbox_state"],"needs_private_handoff")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM vl_test_outbox").fetchone()[0],1)
    def test_private_handoff_and_limit(self):
        self.complete()
        token=self.store.private_handoff(self.sid,"test@example.invalid","review_12345")
        self.assertEqual(self.db.execute("SELECT token_hash FROM entitlements").fetchone()[0],hashlib.sha256(token.encode()).hexdigest())
        with self.assertRaises(CheckoutError): self.store.private_handoff(self.sid,"test@example.invalid","review_12345")
        self.assertEqual(self.store.download(token),b"test")
        with self.assertRaises(CheckoutError): self.store.download(token)
    def test_revocation_blocks_new_paid_event(self):
        self.complete()
        token=self.store.private_handoff(self.sid,"test@example.invalid","review_12345")
        self.assertEqual(self.store.receive_webhook(*self.event("evt_refund","charge.refunded",obj={"id":"ch_test","payment_intent":"pi_test"})),"revoked")
        self.assertEqual(self.store.status(self.sid)["status"],"revoked")
        with self.assertRaises(CheckoutError): self.store.download(token)
        with self.assertRaises(CheckoutError): self.complete("evt_new")
    def test_reject_live_or_invalid_signature(self):
        with self.assertRaises(CheckoutError): self.store.receive_webhook(*self.event(livemode=True))
        raw,signature=self.event()
        with self.assertRaises(CheckoutError): self.store.receive_webhook(raw,signature+"broken")
        self.assertEqual(self.store.status(self.sid)["status"],"pending")
    def test_unpaid_no_entitlement(self):
        self.gateway.session["payment_status"]="unpaid"
        self.assertEqual(self.complete(),"awaiting_payment")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0],0)
    def test_cross_product_collision_rollback(self):
        self.db.execute("INSERT INTO entitlements VALUES(?,?,?,?,?,?,?,?,?,?)",("x","cfss_budget_copilot",self.sid,"test@example.invalid","1",1,2,3,"active","hash"))
        self.db.commit()
        with self.assertRaises(CheckoutError): self.complete()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM vl_test_events").fetchone()[0],0)
        self.assertEqual(self.store.status(self.sid)["status"],"pending")
    def test_unknown_session_rejected(self):
        raw,signature=signed_event(self.config.webhook_secret,sid="cs_test_unknown")
        with self.assertRaises(CheckoutError): self.store.receive_webhook(raw,signature)

    def test_refunded_charge_blocks_fulfillment(self):
        self.gateway.session["payment_intent"]["latest_charge"]["amount_refunded"]=100
        with self.assertRaises(CheckoutError): self.complete()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0],0)
    def test_disputed_charge_blocks_private_handoff(self):
        self.complete()
        self.gateway.session["payment_intent"]["latest_charge"]["disputed"]=True
        with self.assertRaises(CheckoutError): self.store.private_handoff(self.sid,"test@example.invalid","review_12345")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM vl_test_handoffs").fetchone()[0],0)

    def test_refund_after_handoff_denies_download(self):
        self.complete()
        token=self.store.private_handoff(self.sid,"test@example.invalid","review_12345")
        self.gateway.session["payment_intent"]["latest_charge"]["refunded"]=True
        with self.assertRaises(CheckoutError): self.store.download(token)

    def test_signed_dispute_duplicate_cannot_restore_access(self):
        self.complete()
        event = self.event("evt_dispute", "charge.dispute.created", obj={"id":"dp_test","charge":"ch_test","payment_intent":"pi_test"})
        self.assertEqual(self.store.receive_webhook(*event), "revoked")
        self.store = self.new_store()
        self.assertEqual(self.store.receive_webhook(*event), "duplicate_event")
        row = self.store.customer_purchase(self.recovery_code)
        self.assertEqual(row["state"], "revoked")
        with self.assertRaises(CheckoutError):
            self.store.customer_license(row)

    def test_signed_revocation_must_match_the_original_charge(self):
        self.complete()
        event = self.event("evt_mismatch", "charge.refunded", obj={"id":"ch_wrong","payment_intent":"pi_test"})
        with self.assertRaises(CheckoutError):
            self.store.receive_webhook(*event)
        self.assertEqual(self.store.customer_purchase(self.recovery_code)["state"], "paid")

    def test_customer_delivery_and_recovery_survive_restart(self):
        settings = {"VL_CHECKOUT_MODE": "test", "VL_STORAGE_BACKEND": "d1"}
        with patch.dict("os.environ", settings), patch.object(api, "_service", self.store), TestClient(api.app) as client:
            claim = {"recovery_code": self.recovery_code}
            path = "/api/voiceledger/customer/"
            self.assertEqual(client.post(path + "purchase", json=claim).json(), {"status": "pending"})
            self.assertEqual(client.post(path + "download", json=claim).status_code, 404)
            self.complete()
            api._service = self.new_store()
            response = client.post(path + "purchase", json=claim)
            self.assertEqual(response.headers["cache-control"], "no-store")
            purchase = response.json()
            self.assertEqual(purchase["license"]["license_type"], "personal")
            self.assertNotIn(self.recovery_code, response.text)
            self.assertNotIn(self.sid, response.text)
            self.assertEqual(client.post(path + "purchase", json={"recovery_code":"0"*64}).status_code, 404)
            archive = client.post(path + "download", json=claim)
            self.assertEqual(archive.content, b"test")
            self.assertIn("attachment", archive.headers["content-disposition"])
            self.assertEqual(client.post(path + "download", json=claim).status_code, 404)
            self.assertEqual(client.post(path + "purchase", json=claim).json()["license"], purchase["license"])

    def test_checkout_uses_gate_and_closes_independently_of_recovery(self):
        path = "/api/voiceledger/customer/checkout"
        payload = {"gate": "g" * 32, "customer_use": "business", "email": "test@example.com", "recovery_code": "b4" * 32}
        settings = {"VL_CHECKOUT_MODE": "test", "VL_STORAGE_BACKEND": "d1", "VL_CUSTOMER_TEST_GATE": payload["gate"]}
        with patch.dict("os.environ", settings), patch.object(api, "_service", self.store), TestClient(api.app) as client:
            self.assertIn("Continue to Stripe TEST checkout", client.get("/checkout").text)
            self.assertEqual(client.post(path, json={**payload, "gate": "wrong"}).status_code, 403)
            self.assertEqual(client.post(path, json={**payload, "email": "real@elsewhere.test"}).status_code, 400)
            with patch.object(self.store, "start_checkout", return_value={"url":"https://checkout.stripe.com/c/pay/cs_test_new"}) as start:
                self.assertEqual(client.post(path, json=payload).status_code, 200)
                start.assert_called_once_with(payload["email"], "business", order_id=self.store.customer_order_id(payload["recovery_code"]))
            with patch.dict("os.environ", {"VL_CUSTOMER_TEST_GATE": ""}):
                self.assertEqual(client.post(path, json=payload).status_code, 503)
                self.assertNotIn("Continue to Stripe TEST checkout", client.get("/checkout").text)
                self.assertEqual(client.post("/api/voiceledger/customer/purchase", json={"recovery_code": self.recovery_code}).status_code, 200)

    def test_reversed_payment_completion_is_acknowledged_without_fulfillment(self):
        settings = {"VL_CHECKOUT_MODE": "test", "VL_STORAGE_BACKEND": "d1"}
        self.gateway.session["payment_intent"]["latest_charge"]["disputed"] = True
        raw, signature = self.event()
        with patch.dict("os.environ", settings), patch.object(api, "_service", self.store), TestClient(api.app) as client:
            response = client.post("/api/voiceledger/stripe/webhook", content=raw, headers={"Stripe-Signature": signature})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"processed": "payment_reversed"})
        self.assertEqual(self.store.customer_purchase(self.recovery_code)["state"], "pending")

    def test_package_read_failure_releases_reservation(self):
        self.complete()
        with patch.object(self.store.hosted, "fetch_verified_package", side_effect=OSError):
            with self.assertRaises(CheckoutError):
                self.store.customer_download(self.store.customer_purchase(self.recovery_code))
        self.assertEqual(self.store.customer_purchase(self.recovery_code)["download_count"], 0)
        self.assertEqual(self.store.customer_download(self.store.customer_purchase(self.recovery_code)), b"test")

    def test_grant_recheck_failure_releases_reservation(self):
        self.complete()
        real = self.store._active_customer_grant
        def grant(row):
            grant.calls += 1
            if grant.calls > 1:
                if grant.mode == "error":
                    raise CheckoutError("Durable TEST storage unavailable.")
                return []
            return real(row)
        for mode in ("error", "empty"):
            with self.subTest(mode=mode):
                grant.calls = 0
                grant.mode = mode
                self.db.execute("UPDATE vl_test_outbox SET download_count=0 WHERE session_id=?", (self.sid,))
                self.db.commit()
                with patch.object(self.store, "_active_customer_grant", side_effect=grant):
                    with self.assertRaises(CheckoutError):
                        self.store.customer_download(self.store.customer_purchase(self.recovery_code))
                self.assertEqual(self.db.execute("SELECT download_count FROM vl_test_outbox").fetchone()[0], 0)

    def test_revocation_during_package_read_keeps_reservation(self):
        self.complete()
        def revoke():
            self.db.execute("UPDATE entitlements SET state='revoked', token_hash=? WHERE session_id=?", ("f" * 64, self.sid))
            self.db.execute("UPDATE vl_test_orders SET state='revoked' WHERE session_id=?", (self.sid,))
            self.db.execute("UPDATE vl_test_outbox SET state='revoked', expires_at=NULL WHERE session_id=?", (self.sid,))
            self.db.commit()
            return b"test"
        with patch.object(self.store.hosted, "fetch_verified_package", side_effect=revoke):
            with self.assertRaises(CheckoutError):
                self.store.customer_download(self.store.customer_purchase(self.recovery_code))
        state, count = self.db.execute("SELECT state, download_count FROM vl_test_outbox").fetchone()
        self.assertEqual((state, count), ("revoked", 1))

    def test_support_recovery_restores_exhausted_download_and_preserves_license(self):
        self.complete()
        original = self.store.customer_purchase(self.recovery_code)
        license_record = self.store.customer_license(original)
        self.assertEqual(self.store.customer_download(original), b"test")
        with self.assertRaises(CheckoutError):
            self.store.customer_download(original)

        code = self.store.recover_customer_access(self.sid, "test@example.invalid", "case_001")
        reopened = self.new_store()
        recovered = reopened.customer_purchase(code)
        self.assertEqual(recovered["download_count"], 0)
        self.assertEqual(reopened.customer_license(recovered), license_record)
        self.assertEqual(reopened.customer_download(recovered), b"test")
        self.assertNotIn(code, str(self.db.execute("SELECT * FROM vl_test_handoffs").fetchone()[:]))
        with self.assertRaises(CheckoutError):
            reopened.customer_purchase(self.recovery_code)
        with self.assertRaises(CheckoutError):
            reopened.customer_download(original)
        with self.assertRaises(CheckoutError):
            reopened.recover_customer_access(self.sid, "test@example.invalid", "case_001")
        with self.assertRaises(CheckoutError):
            reopened.private_handoff(self.sid, "test@example.invalid", "legacy_002")

        next_code = reopened.recover_customer_access(self.sid, "test@example.invalid", "case_002")
        with self.assertRaises(CheckoutError):
            reopened.customer_purchase(code)
        self.assertEqual(reopened.customer_license(reopened.customer_purchase(next_code)), license_record)

    def test_support_reissue_checks_customer_and_stripe_reversal(self):
        self.complete()
        for email, disputed in [("wrong@example.invalid", False), ("test@example.invalid", True)]:
            with self.subTest(email=email, disputed=disputed):
                self.gateway.session["payment_intent"]["latest_charge"]["disputed"] = disputed
                with self.assertRaises(CheckoutError):
                    self.store.recover_customer_access(self.sid, email, "case_003")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM vl_test_handoffs").fetchone()[0], 0)

    def test_reissue_during_package_read_blocks_old_grant_and_preserves_new_allowance(self):
        self.complete()
        original = self.store.customer_purchase(self.recovery_code)
        def rotate_during_read():
            self.store.recover_customer_access(self.sid, "test@example.invalid", "case_004")
            return b"test"
        with patch.object(self.store.hosted, "fetch_verified_package", side_effect=rotate_during_read):
            with self.assertRaises(CheckoutError):
                self.store.customer_download(original)
        self.assertEqual(self.db.execute("SELECT download_count FROM vl_test_outbox").fetchone()[0], 0)
