import os
import unittest
from unittest.mock import patch,Mock
from flow import CheckoutError
from test_flow import signed_event
import private_rehearsal as r

class RehearsalTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{"VL_CHECKOUT_MODE":"disabled","VL_STORAGE_BACKEND":"d1","VL_REHEARSAL_RUN":"dec07test2026","VL_STRIPE_WEBHOOK_SECRET":"whsec_test_secret"})
        self.env.start();self.addCleanup(self.env.stop)
    def test_identity_is_distinct_and_stable(self):
        self.assertNotEqual(r.identity("personal"),r.identity("business"))
        self.assertEqual(r.identity("personal"),r.identity("personal"))
    def test_wrong_order_is_rejected(self):
        s=Mock();s._order.return_value={"email":"other@example.com","order_id":"other","customer_use":"personal"}
        with patch.object(r,"store",return_value=s):
            with self.assertRaises(CheckoutError):r.receive(*signed_event("whsec_test_secret"))
            s.receive_webhook.assert_not_called()
    def test_verified_order_calls_handler(self):
        email,oid=r.identity("personal");s=Mock();s._order.return_value={"email":email,"order_id":oid,"customer_use":"personal"}
        s.receive_webhook.return_value="queued_for_delivery"
        with patch.object(r,"store",return_value=s):
            self.assertEqual(r.receive(*signed_event("whsec_test_secret")),"queued_for_delivery")
    def test_public_enabled_configuration_rejected(self):
        with patch.dict(os.environ,{"VL_CHECKOUT_MODE":"test"}):
            with self.assertRaises(CheckoutError):r.identity("personal")
    def test_full_refund_requires_test_mode_and_exact_amount(self):
        session={"id":"cs_test_sample","livemode":False,"amount_total":3900,"payment_intent":{"id":"pi_sample","livemode":False,"latest_charge":{"id":"ch_sample","livemode":False,"payment_intent":"pi_sample","paid":True,"currency":"usd","amount":3900,"refunded":True,"amount_refunded":3900,"disputed":False}}}
        self.assertEqual(r.refunded_charge(session)["id"],"ch_sample")
        session["payment_intent"]["latest_charge"]["amount_refunded"]=100
        with self.assertRaises(CheckoutError):r.refunded_charge(session)
        session["payment_intent"]["latest_charge"]["amount_refunded"]=3900
        session["livemode"]=True
        with self.assertRaises(CheckoutError):r.refunded_charge(session)
