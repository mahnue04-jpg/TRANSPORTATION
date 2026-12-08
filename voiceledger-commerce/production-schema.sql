-- Apply only to the dedicated VoiceLedger production D1 database.
CREATE TABLE IF NOT EXISTS vl_live_orders (
    order_id TEXT PRIMARY KEY CHECK(length(order_id) = 32),
    session_id TEXT UNIQUE CHECK(session_id IS NULL OR substr(session_id,1,8) = 'cs_live_'),
    payment_intent TEXT UNIQUE,
    email TEXT NOT NULL,
    customer_use TEXT NOT NULL CHECK(customer_use IN ('personal','business')),
    recovery_hash TEXT NOT NULL UNIQUE,
    package_hash TEXT NOT NULL,
    package_version TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','paid','revoked')),
    license_id TEXT UNIQUE,
    created_at INTEGER NOT NULL,
    paid_at INTEGER,
    downloads INTEGER NOT NULL DEFAULT 0 CHECK(downloads >= 0)
);
CREATE TABLE IF NOT EXISTS vl_live_recovery_events (
    reference TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES vl_live_orders(order_id),
    previous_hash TEXT NOT NULL,
    next_hash TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TRIGGER IF NOT EXISTS vl_live_replace_recovery AFTER INSERT ON vl_live_recovery_events BEGIN
    UPDATE vl_live_orders SET recovery_hash=NEW.next_hash, downloads=0
    WHERE order_id=NEW.order_id AND state='paid' AND recovery_hash=NEW.previous_hash;
    SELECT CASE WHEN changes() <> 1 THEN RAISE(ABORT,'Stale or revoked purchase') END;
END;
