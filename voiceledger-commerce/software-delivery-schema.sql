CREATE TABLE IF NOT EXISTS packages (
    sku TEXT NOT NULL,
    version TEXT NOT NULL,
    object_key TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    PRIMARY KEY (sku, version)
);

CREATE TABLE IF NOT EXISTS entitlements (
    entitlement_id TEXT PRIMARY KEY,
    sku TEXT NOT NULL,
    session_id TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL,
    version TEXT NOT NULL,
    purchased_at INTEGER NOT NULL,
    support_until INTEGER NOT NULL,
    refund_until INTEGER NOT NULL,
    state TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE
);

-- Durable delivery audit. Never store raw tokens, secrets, or package bytes.
CREATE TABLE IF NOT EXISTS delivery_events (
    event_id TEXT PRIMARY KEY,
    sku TEXT NOT NULL,
    session_id TEXT,
    entitlement_id TEXT,
    event_type TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
