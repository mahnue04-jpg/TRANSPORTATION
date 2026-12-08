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
