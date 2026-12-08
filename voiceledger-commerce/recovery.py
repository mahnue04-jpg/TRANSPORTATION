"""Private operator-only TEST recovery. Never expose as a public route.

Operator must independently verify customer identity and refund/dispute status
in the Stripe TEST dashboard before using this module. No automatic email.

Covers lost-token and consumed-token resend after private review. Does not
restore revoked, disputed, or chargeback-blocked orders.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import time

from flow import CheckoutError, email_normalized


def recover_delivery(store, session_id, verified_email, *, review_reference):
    """Rotate a paid order's token after private operator review; return status only."""
    if not isinstance(session_id, str) or not re.fullmatch(r"cs_test_[a-zA-Z0-9_]+", session_id):
        raise CheckoutError("Unknown test order.")
    email = email_normalized(verified_email)
    if not isinstance(review_reference, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", review_reference):
        raise CheckoutError("Private operator review reference required.")
    with store.db() as db:
        row = db.execute("SELECT * FROM orders WHERE session_id=?", (session_id,)).fetchone()
    if not row or row["email"] != email:
        raise CheckoutError("Unknown test order.")
    if row["state"] == "revoked":
        raise CheckoutError("Order is not recoverable.")
    # Block recovery when any revocation review already exists for this session.
    with store.db() as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS entitlement_reviews (
          reference TEXT PRIMARY KEY, session_id TEXT NOT NULL,
          reason TEXT NOT NULL, created_at INTEGER NOT NULL)"""
        )
        prior_revoke = db.execute(
            "SELECT reason FROM entitlement_reviews WHERE session_id=? ORDER BY created_at DESC LIMIT 1",
            (session_id,),
        ).fetchone()
    if prior_revoke:
        raise CheckoutError("Order is not recoverable.")
    session = store.gateway.retrieve(session_id)
    store._validate_paid_session(session, row)
    if getattr(store, "hosted", None) is not None:
        active = store.hosted.active_entitlement(session_id)
        if active is None:
            raise CheckoutError("Order is not recoverable.")
    now = int(time.time())
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """CREATE TABLE IF NOT EXISTS recovery_reviews (
            reference TEXT PRIMARY KEY, session_id TEXT NOT NULL, created_at INTEGER NOT NULL)"""
        )
        existing = db.execute(
            "SELECT session_id FROM recovery_reviews WHERE reference=?",
            (review_reference,),
        ).fetchone()
        if existing:
            db.rollback()
            if existing["session_id"] != session_id:
                raise CheckoutError("Review reference already used.")
            return "already_reviewed"
        current = db.execute(
            "SELECT state FROM orders WHERE session_id=?",
            (session_id,),
        ).fetchone()
        if not current or current["state"] not in ("pending", "paid"):
            db.rollback()
            raise CheckoutError("Order is not recoverable.")
        # Replay returns above, before any hosted write. Rotating earlier would
        # replace the live D1 hash with a token this call then discards.
        token = secrets.token_urlsafe(32)
        if getattr(store, "hosted", None) is not None:
            try:
                store.hosted.rotate_token(session_id, token, now=now)
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                raise CheckoutError("Order is not recoverable.") from exc
        db.execute(
            "INSERT INTO recovery_reviews VALUES (?,?,?)",
            (review_reference, session_id, now),
        )
        db.execute(
            "UPDATE orders SET state='paid', paid_at=COALESCE(paid_at,?) WHERE session_id=?",
            (now, session_id),
        )
        db.execute(
            """INSERT INTO entitlements (session_id,token_hash,expires_at,download_count)
            VALUES (?,?,?,0) ON CONFLICT(session_id) DO UPDATE SET token_hash=excluded.token_hash,
            expires_at=excluded.expires_at,download_count=0""",
            (
                session_id,
                hashlib.sha256(token.encode()).hexdigest(),
                now + store.settings.token_ttl_seconds,
            ),
        )
        db.execute(
            """INSERT INTO delivery_outbox (session_id,email,token,state,created_at)
            VALUES (?,?,?,'queued',?) ON CONFLICT(session_id) DO UPDATE SET
            token=excluded.token,state='queued',created_at=excluded.created_at""",
            (session_id, email, token, now),
        )
        db.commit()
    try:
        from nci_bridge import publish_commerce_event

        publish_commerce_event(
            "voiceledger.delivery_recovered",
            session_id=session_id,
            detail={"review_reference_present": True, "outcome": "queued_for_private_operator_delivery"},
            severity="medium",
        )
    except Exception:  # noqa: BLE001 — NCI must never block recovery
        pass
    return "queued_for_private_operator_delivery"
