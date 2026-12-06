"""Private TEST operator control; no public endpoint or Stripe refund action.

Mirrors hosted revocation policy from staging_delivery / staging_runtime:
- voluntary ``refund`` only within the 14-day window
- ``dispute``, ``chargeback``, ``security``, ``legal_refund`` revoke at any time
"""
from __future__ import annotations

import re
import time

from flow import CheckoutError
from staging_delivery import (
    LATER_REVOCATION_REASONS,
    REFUND_WINDOW_DAYS,
    VOLUNTARY_REFUND_REASON,
)

ALLOWED_REASONS = frozenset({VOLUNTARY_REFUND_REASON}) | LATER_REVOCATION_REASONS


def revoke_delivery(store, session_id, *, reason, review_reference, now=None):
    if not isinstance(session_id, str) or not re.fullmatch(r"cs_test_[A-Za-z0-9_]+", session_id):
        raise CheckoutError("Unknown test order.")
    if reason not in ALLOWED_REASONS:
        raise CheckoutError("Invalid revocation reason.")
    if not isinstance(review_reference, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", review_reference):
        raise CheckoutError("Private operator review reference required.")
    stamp = int(time.time()) if now is None else int(now)
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """CREATE TABLE IF NOT EXISTS entitlement_reviews (
          reference TEXT PRIMARY KEY, session_id TEXT NOT NULL,
          reason TEXT NOT NULL, created_at INTEGER NOT NULL)"""
        )
        prior = db.execute(
            "SELECT session_id,reason FROM entitlement_reviews WHERE reference=?",
            (review_reference,),
        ).fetchone()
        if prior:
            db.rollback()
            if prior["session_id"] != session_id or prior["reason"] != reason:
                raise CheckoutError("Review reference already used.")
            return "already_reviewed"
        row = db.execute(
            "SELECT state, paid_at, created_at FROM orders WHERE session_id=?",
            (session_id,),
        ).fetchone()
        if not row:
            db.rollback()
            raise CheckoutError("Unknown test order.")
        if reason == VOLUNTARY_REFUND_REASON:
            purchased = int(row["paid_at"] or row["created_at"] or stamp)
            refund_until = purchased + REFUND_WINDOW_DAYS * 24 * 3600
            if stamp > refund_until:
                db.rollback()
                raise CheckoutError("Voluntary refund window closed.")
        db.execute(
            "INSERT INTO entitlement_reviews VALUES (?,?,?,?)",
            (review_reference, session_id, reason, stamp),
        )
        db.execute("UPDATE orders SET state='revoked' WHERE session_id=?", (session_id,))
        db.execute("DELETE FROM entitlements WHERE session_id=?", (session_id,))
        db.execute(
            "UPDATE delivery_outbox SET state='revoked',token='' WHERE session_id=?",
            (session_id,),
        )
        db.commit()
    if getattr(store, "hosted", None) is not None:
        try:
            store.hosted.revoke(session_id, reason, stamp)
        except Exception:
            # Local SQLite revoke already committed; hosted mirror is best-effort in TEST.
            pass
    return "revoked"
