"""Operator outbox CLI — TEST purchase → private download handoff (no live pay)."""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from flow import CheckoutError
from operator_outbox import fulfill, list_outbox, main
from recovery import recover_delivery
from test_flow import CommerceTests


class OperatorOutboxTests(CommerceTests):
    def _queue_paid(self):
        from test_flow import signed_event

        self.paid()
        raw, sig = signed_event(self.config.webhook_secret)
        self.assertEqual(self.store.receive_webhook(raw, sig), "queued_for_delivery")

    def test_list_hides_token_and_full_email(self):
        self._queue_paid()
        rows = list_outbox(self.store)
        self.assertTrue(rows)
        row = next(r for r in rows if r["session_id"] == self.order["session_id"])
        self.assertNotIn("email", row)
        self.assertIn("email_hint", row)
        self.assertIn("token_fingerprint", row)
        self.assertTrue(row["token_fingerprint"])
        self.assertEqual(row["outbox_state"], "queued")

    def test_fulfill_marks_delivered_and_optional_reveal(self):
        self._queue_paid()
        with self.store.db() as db:
            token = db.execute(
                "SELECT token FROM delivery_outbox WHERE session_id=?",
                (self.order["session_id"],),
            ).fetchone()[0]
        result = fulfill(self.store, self.order["session_id"], reveal_token=True)
        self.assertEqual(result["outbox_state"], "delivered")
        self.assertEqual(result["token"], token)
        self.assertIn(token, result["download_url_path"])
        self.assertEqual(self.store.download(token), b"fake licensed ZIP for local tests only")
        with self.store.db() as db:
            state = db.execute(
                "SELECT state FROM delivery_outbox WHERE session_id=?",
                (self.order["session_id"],),
            ).fetchone()[0]
        self.assertEqual(state, "delivered")

    def test_fulfill_requires_recovery_when_token_missing(self):
        self._queue_paid()
        with self.store.db() as db:
            db.execute(
                "UPDATE delivery_outbox SET token='', state='needs_operator_recovery' WHERE session_id=?",
                (self.order["session_id"],),
            )
        with self.assertRaises(CheckoutError):
            fulfill(self.store, self.order["session_id"])

    def test_status_includes_outbox_without_token(self):
        self._queue_paid()
        status = self.store.status(self.order["session_id"])
        self.assertEqual(status["status"], "paid")
        self.assertEqual(status["outbox_state"], "queued")
        self.assertNotIn("token", status)
        self.assertTrue(status["token_fingerprint"])


if __name__ == "__main__":
    unittest.main()
