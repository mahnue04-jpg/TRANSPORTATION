import unittest
import test_flow
from flow import CheckoutError
from recovery import recover_delivery
from entitlement_admin import revoke_delivery

class EntitlementTests(test_flow.CommerceTests):
    def revoke(self, reason="refund", reference="refund_review_001"):
        return revoke_delivery(self.store,self.order["session_id"],reason=reason,review_reference=reference)

    def test_revocation_removes_delivery_and_blocks_late_payment(self):
        self.paid()
        recover_delivery(self.store,self.order["session_id"],"customer@example.com",review_reference="initial_review_001")
        with self.store.db() as db:
            token=db.execute("SELECT token FROM delivery_outbox").fetchone()[0]
        self.assertEqual(self.revoke(),"revoked")
        self.assertEqual(self.revoke(),"already_reviewed")
        with self.assertRaises(CheckoutError):
            self.store.download(token)
        with self.assertRaises(CheckoutError):
            recover_delivery(self.store,self.order["session_id"],"customer@example.com",review_reference="second_review_001")
        raw,sig=test_flow.signed_event(self.config.webhook_secret)
        self.assertEqual(self.store.receive_webhook(raw,sig),"blocked_order")
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entitlements").fetchone()[0],0)
            self.assertEqual(tuple(db.execute("SELECT state,token FROM delivery_outbox").fetchone()),("revoked",""))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entitlement_reviews").fetchone()[0],1)

    def test_existing_token_denied_if_order_blocked(self):
        self.paid()
        recover_delivery(self.store,self.order["session_id"],"customer@example.com",review_reference="initial_review_001")
        with self.store.db() as db:
            token=db.execute("SELECT token FROM delivery_outbox").fetchone()[0]
            db.execute("UPDATE orders SET state='revoked'")
        with self.assertRaises(CheckoutError):
            self.store.download(token)

    def test_pending_dispute_blocks_payment_and_invalid_review(self):
        with self.assertRaises(CheckoutError):
            self.revoke(reference="bad")
        self.assertEqual(self.revoke(reason="dispute"),"revoked")
        with self.assertRaises(CheckoutError):
            self.revoke(reason="security")
        self.paid()
        raw,sig=test_flow.signed_event(self.config.webhook_secret)
        self.assertEqual(self.store.receive_webhook(raw,sig),"blocked_order")
        self.assertEqual(self.store.status(self.order["session_id"])["status"],"revoked")

    def test_voluntary_refund_window_and_chargeback_reasons(self):
        self.paid()
        recover_delivery(
            self.store,
            self.order["session_id"],
            "customer@example.com",
            review_reference="window_review_001",
        )
        with self.store.db() as db:
            paid_at = db.execute(
                "SELECT paid_at FROM orders WHERE session_id=?",
                (self.order["session_id"],),
            ).fetchone()[0]
        # Outside 14-day voluntary window: refuse
        with self.assertRaises(CheckoutError):
            revoke_delivery(
                self.store,
                self.order["session_id"],
                reason="refund",
                review_reference="late_refund_001",
                now=paid_at + 15 * 24 * 3600,
            )
        # Chargeback always revokes
        self.assertEqual(
            revoke_delivery(
                self.store,
                self.order["session_id"],
                reason="chargeback",
                review_reference="chargeback_review_001",
                now=paid_at + 40 * 24 * 3600,
            ),
            "revoked",
        )
        with self.assertRaises(CheckoutError):
            recover_delivery(
                self.store,
                self.order["session_id"],
                "customer@example.com",
                review_reference="after_chargeback_001",
            )
