"""Private TEST operator control; no public endpoint or Stripe refund action."""
import re
import time
from flow import CheckoutError

def revoke_delivery(store, session_id, *, reason, review_reference):
    if not isinstance(session_id,str) or not re.fullmatch(r"cs_test_[A-Za-z0-9_]+",session_id):
        raise CheckoutError("Unknown test order.")
    if reason not in ("refund","dispute","security"):
        raise CheckoutError("Invalid revocation reason.")
    if not isinstance(review_reference,str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}",review_reference):
        raise CheckoutError("Private operator review reference required.")
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS entitlement_reviews (
          reference TEXT PRIMARY KEY, session_id TEXT NOT NULL,
          reason TEXT NOT NULL, created_at INTEGER NOT NULL)""")
        prior=db.execute("SELECT session_id,reason FROM entitlement_reviews WHERE reference=?",(review_reference,)).fetchone()
        if prior:
            db.rollback()
            if prior["session_id"] != session_id or prior["reason"] != reason:
                raise CheckoutError("Review reference already used.")
            return "already_reviewed"
        row=db.execute("SELECT state FROM orders WHERE session_id=?",(session_id,)).fetchone()
        if not row:
            db.rollback()
            raise CheckoutError("Unknown test order.")
        db.execute("INSERT INTO entitlement_reviews VALUES (?,?,?,?)",(review_reference,session_id,reason,int(time.time())))
        db.execute("UPDATE orders SET state='revoked' WHERE session_id=?",(session_id,))
        db.execute("DELETE FROM entitlements WHERE session_id=?",(session_id,))
        db.execute("UPDATE delivery_outbox SET state='revoked',token='' WHERE session_id=?",(session_id,))
        db.commit()
    return "revoked"
