import unittest
from test_flow import CommerceTests, signed_event
from recovery import recover_delivery
from flow import CheckoutError

class RecoveryTests(CommerceTests):
    def recover(self, reference="review_0001", email="customer@example.com"):
        return recover_delivery(self.store,self.order["session_id"],email,review_reference=reference)

    def token(self):
        with self.store.db() as db:
            return db.execute("SELECT token FROM delivery_outbox").fetchone()[0]

    def test_recover_missed_webhook(self):
        self.paid()
        self.assertEqual(self.recover(),"queued_for_private_operator_delivery")
        self.assertEqual(self.store.status(self.order["session_id"])["status"],"paid")
        token=self.token()
        self.assertEqual(self.recover(),"already_reviewed")
        self.assertEqual(self.token(),token)
        raw,sig=signed_event(self.config.webhook_secret)
        self.assertEqual(self.store.receive_webhook(raw,sig),"already_fulfilled")
        self.assertEqual(self.token(),token)

    def test_rotate_consumed_token(self):
        self.paid()
        self.recover()
        old=self.token()
        self.store.download(old)
        self.recover("review_0002")
        new=self.token()
        self.assertNotEqual(old,new)
        with self.assertRaises(CheckoutError):
            self.store.download(old)
        self.assertEqual(self.store.download(new),b"fake licensed ZIP for local tests only")

    def test_reject_unpaid_wrong_identity_and_missing_review(self):
        with self.assertRaises(CheckoutError):
            self.recover()
        self.paid()
        with self.assertRaises(CheckoutError):
            self.recover(email="other@example.com")
        with self.assertRaises(CheckoutError):
            self.recover("bad")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0],0)

    def test_reject_revoked_order(self):
        self.paid()
        with self.store.db() as db:
            db.execute("UPDATE orders SET state='revoked'")
        with self.assertRaises(CheckoutError):
            self.recover()

# Import the fixture class through its module in future to avoid collecting its
# inherited baseline tests twice; this suite currently deliberately reruns them.
