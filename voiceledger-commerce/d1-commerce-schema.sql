-- VoiceLedger TEST-only durable state. No raw download tokens or live sessions.
CREATE TABLE IF NOT EXISTS vl_test_orders (
 session_id TEXT PRIMARY KEY CHECK(substr(session_id,1,8)='cs_test_'),
 order_id TEXT NOT NULL UNIQUE, email TEXT NOT NULL, customer_use TEXT NOT NULL CHECK(customer_use IN ('personal','business')),
 price_id TEXT NOT NULL, created_at INTEGER NOT NULL, paid_at INTEGER,
 state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','paid','revoked'))
);
CREATE TABLE IF NOT EXISTS vl_test_events (
 event_id TEXT PRIMARY KEY CHECK(substr(event_id,1,4)='evt_'),
 session_id TEXT NOT NULL REFERENCES vl_test_orders(session_id),
 kind TEXT NOT NULL CHECK(kind IN ('checkout.session.completed','checkout.session.async_payment_succeeded')),
 processed_at INTEGER NOT NULL, entitlement_id TEXT NOT NULL,
 token_hash TEXT NOT NULL, version TEXT NOT NULL, support_until INTEGER NOT NULL, refund_until INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS vl_test_outbox (
 session_id TEXT PRIMARY KEY REFERENCES vl_test_orders(session_id),
 state TEXT NOT NULL CHECK(state IN ('needs_private_handoff','delivered','revoked')),
 created_at INTEGER NOT NULL, expires_at INTEGER, download_count INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS vl_test_revocations (
 event_id TEXT PRIMARY KEY CHECK(substr(event_id,1,4)='evt_'),
 session_id TEXT NOT NULL REFERENCES vl_test_orders(session_id),
 reason TEXT NOT NULL, created_at INTEGER NOT NULL, cleared_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vl_test_handoffs (
 reference TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES vl_test_orders(session_id),
 token_hash TEXT NOT NULL UNIQUE, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL
);
CREATE TRIGGER IF NOT EXISTS vl_test_paid AFTER INSERT ON vl_test_events BEGIN
 SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM vl_test_orders WHERE session_id=NEW.session_id AND state IN ('pending','paid'))
 THEN RAISE(ABORT,'Unknown or revoked TEST order') END;
 INSERT INTO entitlements(entitlement_id,sku,session_id,email,version,purchased_at,support_until,refund_until,state,token_hash)
 SELECT NEW.entitlement_id,'voiceledger_pro',session_id,email,NEW.version,NEW.processed_at,NEW.support_until,NEW.refund_until,'active',NEW.token_hash
 FROM vl_test_orders WHERE session_id=NEW.session_id
 ON CONFLICT(session_id) DO NOTHING;
 SELECT CASE WHEN NOT EXISTS (
 SELECT 1 FROM entitlements e JOIN vl_test_orders o ON o.session_id=e.session_id
 WHERE e.session_id=NEW.session_id AND e.sku='voiceledger_pro' AND e.state='active' AND e.email=o.email
 ) THEN RAISE(ABORT,'Conflicting or revoked entitlement') END;
 UPDATE vl_test_orders SET state='paid',paid_at=COALESCE(paid_at,NEW.processed_at) WHERE session_id=NEW.session_id;
 INSERT INTO vl_test_outbox(session_id,state,created_at) VALUES(NEW.session_id,'needs_private_handoff',NEW.processed_at)
 ON CONFLICT(session_id) DO NOTHING;
END;
CREATE TRIGGER IF NOT EXISTS vl_test_revoked AFTER INSERT ON vl_test_revocations BEGIN
 SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM vl_test_orders WHERE session_id=NEW.session_id)
 THEN RAISE(ABORT,'Unknown TEST order') END;
 UPDATE entitlements SET state='revoked',token_hash=NEW.cleared_hash WHERE session_id=NEW.session_id AND sku='voiceledger_pro';
 UPDATE vl_test_orders SET state='revoked' WHERE session_id=NEW.session_id;
 UPDATE vl_test_outbox SET state='revoked',expires_at=NULL WHERE session_id=NEW.session_id;
END;
CREATE TRIGGER IF NOT EXISTS vl_test_handoff AFTER INSERT ON vl_test_handoffs BEGIN
 SELECT CASE WHEN NOT EXISTS (
 SELECT 1 FROM vl_test_orders o JOIN entitlements e ON e.session_id=o.session_id JOIN vl_test_outbox b ON b.session_id=o.session_id
 WHERE o.session_id=NEW.session_id AND o.state='paid' AND e.sku='voiceledger_pro' AND e.state='active' AND b.state<>'revoked'
 ) THEN RAISE(ABORT,'Not deliverable') END;
 UPDATE entitlements SET token_hash=NEW.token_hash WHERE session_id=NEW.session_id AND sku='voiceledger_pro' AND state='active';
 UPDATE vl_test_outbox SET state='delivered',expires_at=NEW.expires_at,download_count=0 WHERE session_id=NEW.session_id;
END;
