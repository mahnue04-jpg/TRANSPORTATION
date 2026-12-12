-- Isolated owner-ops schema for database: nova_central_intelligence_staging
-- Neon project: amicor-nova-commerce-staging (royal-boat-33994322)
-- Branch: br-twilight-frog-bcxj82lg
-- Do NOT run against production customer databases.

CREATE SCHEMA IF NOT EXISTS nova_central_owner_ops;

CREATE TABLE IF NOT EXISTS nova_central_owner_ops.schema_migrations (
  version INTEGER PRIMARY KEY,
  applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS nova_central_owner_ops.comments (
  id TEXT PRIMARY KEY,
  organization_id TEXT NOT NULL,
  owner_user_id TEXT NOT NULL,
  product_id TEXT NOT NULL,
  parent_id TEXT,
  body_sanitized TEXT NOT NULL,
  created_at TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  UNIQUE(organization_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS nova_central_owner_ops.assignments (
  id TEXT PRIMARY KEY,
  organization_id TEXT NOT NULL,
  owner_user_id TEXT NOT NULL,
  product_id TEXT NOT NULL,
  title TEXT NOT NULL,
  priority TEXT NOT NULL,
  due_date TEXT,
  status TEXT NOT NULL,
  agent_status TEXT NOT NULL,
  progress_pct INTEGER NOT NULL,
  evidence_refs TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  UNIQUE(organization_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS nova_central_owner_ops.audit_events (
  id TEXT PRIMARY KEY,
  organization_id TEXT NOT NULL,
  actor_user_id TEXT NOT NULL,
  action TEXT NOT NULL,
  entity_type TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  detail_sanitized TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS nova_central_owner_ops.scheduler_controls (
  organization_id TEXT PRIMARY KEY,
  paused SMALLINT NOT NULL CHECK (paused IN (0, 1)),
  last_heartbeat_at TEXT,
  next_run_at TEXT,
  updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS comments_org_owner_created_idx
  ON nova_central_owner_ops.comments (organization_id, owner_user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS assignments_org_owner_updated_idx
  ON nova_central_owner_ops.assignments (organization_id, owner_user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS audit_org_created_idx
  ON nova_central_owner_ops.audit_events (organization_id, created_at DESC);

INSERT INTO nova_central_owner_ops.schema_migrations (version)
VALUES (1)
ON CONFLICT DO NOTHING;
