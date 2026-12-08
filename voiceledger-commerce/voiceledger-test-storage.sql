-- Isolated TEST commerce state. Never modify the existing shared package or
-- entitlement tables here. Never persist plaintext download tokens.
CREATE TABLE IF NOT EXISTS voiceledger_test_orders (
 session_id TEXT PRIMARY KEY CHECK(substr(session_id,1,8)='cs_test_'),
 order_id TEXT NOT NULL UNIQUE, email TEXT NOT NULL,
 customer_use TEXT NOT NULL, price_id TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','paid','revoked')),
 created_at INTEGER NOT NULL, paid_at INTEGER
);
CREATE TABLE IF NOT EXISTS voiceledger_test_events (
 event_id TEXT PRIMARY KEY CHECK(substr(event_id,1,4)='evt_'),
 session_id TEXT NOT NULL REFERENCES voiceledger_test_orders(session_id),
 kind TEXT NOT NULL CHECK(kind IN ('checkout.session.completed','checkout.session.async_payment_succeeded')),
 processed_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS voiceledger_test_outbox (
 session_id TEXT PRIMARY KEY REFERENCES voiceledger_test_orders(session_id),
 state TEXT NOT NULL CHECK(state IN ('needs_private_handoff','delivered','revoked')),
 created_at INTEGER NOT NULL
);
-- Accept a completion only after the server has independently checked Stripe
-- and the matching hosted entitlement exists. One statement commits event,
-- order transition and queue together. Duplicate events cannot create a new
-- delivery. A revoked order cannot be revived.
CREATE TRIGGER IF NOT EXISTS voiceledger_test_complete
AFTER INSERT ON voiceledger_test_events
BEGIN
 SELECT CASE WHEN NOT EXISTS (
   SELECT 1 FROM voiceledger_test_orders o JOIN entitlements e ON e.session_id=o.session_id
   WHERE o.session_id=NEW.session_id AND o.state IN ('pending','paid')
     AND e.sku='voiceledger_pro' AND e.state='active' AND e.email=o.email
 ) THEN RAISE(ABORT,'TEST order or active entitlement unavailable') END;
 UPDATE voiceledger_test_orders SET state='paid',paid_at=COALESCE(paid_at,NEW.processed_at)
 WHERE session_id=NEW.session_id AND state IN ('pending','paid');
 INSERT INTO voiceledger_test_outbox(session_id,state,created_at)
 VALUES(NEW.session_id,'needs_private_handoff',NEW.processed_at)
 ON CONFLICT(session_id) DO NOTHING;
END;
