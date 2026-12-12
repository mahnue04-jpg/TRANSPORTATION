-- Enterprise HQ schema v2 for nova_central_owner_ops (staging only).
-- Run as Neon provisioner after v1. Restricted app role must NOT run DDL.

CREATE SCHEMA IF NOT EXISTS nova_central_owner_ops;

CREATE TABLE IF NOT EXISTS nova_central_owner_ops.business_objectives (
  id TEXT PRIMARY KEY,
  organization_id TEXT NOT NULL,
  owner_user_id TEXT NOT NULL,
  title TEXT NOT NULL,
  description TEXT,
  deadline TEXT,
  status TEXT NOT NULL,
  progress_pct INTEGER NOT NULL,
  completion_evidence TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  UNIQUE(organization_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS nova_central_owner_ops.acquisition_pipelines (
  id TEXT PRIMARY KEY,
  organization_id TEXT NOT NULL,
  owner_user_id TEXT NOT NULL,
  objective_id TEXT NOT NULL,
  stage INTEGER NOT NULL,
  stage_key TEXT NOT NULL,
  status TEXT NOT NULL,
  prospect_ref TEXT,
  product_id TEXT,
  evidence TEXT,
  updated_at TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  UNIQUE(organization_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS nova_central_owner_ops.marketing_campaigns (
  id TEXT PRIMARY KEY,
  organization_id TEXT NOT NULL,
  owner_user_id TEXT NOT NULL,
  channel TEXT NOT NULL,
  title TEXT NOT NULL,
  status TEXT NOT NULL,
  budget_cents INTEGER NOT NULL,
  conversion_goal TEXT NOT NULL,
  evidence TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  UNIQUE(organization_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS nova_central_owner_ops.execution_history (
  id TEXT PRIMARY KEY,
  organization_id TEXT NOT NULL,
  actor_user_id TEXT NOT NULL,
  action TEXT NOT NULL,
  detail_sanitized TEXT,
  created_at TEXT NOT NULL
);

ALTER TABLE nova_central_owner_ops.assignments
  ADD COLUMN IF NOT EXISTS objective_id TEXT;
ALTER TABLE nova_central_owner_ops.assignments
  ADD COLUMN IF NOT EXISTS division TEXT;
ALTER TABLE nova_central_owner_ops.assignments
  ADD COLUMN IF NOT EXISTS task_scope TEXT;
ALTER TABLE nova_central_owner_ops.assignments
  ADD COLUMN IF NOT EXISTS authorization_required SMALLINT NOT NULL DEFAULT 0;
ALTER TABLE nova_central_owner_ops.assignments
  ADD COLUMN IF NOT EXISTS authorization_status TEXT NOT NULL DEFAULT 'none';
ALTER TABLE nova_central_owner_ops.assignments
  ADD COLUMN IF NOT EXISTS spending_limit_cents INTEGER;
ALTER TABLE nova_central_owner_ops.assignments
  ADD COLUMN IF NOT EXISTS failure_reason TEXT;
ALTER TABLE nova_central_owner_ops.assignments
  ADD COLUMN IF NOT EXISTS retry_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE nova_central_owner_ops.assignments
  ADD COLUMN IF NOT EXISTS max_retries INTEGER NOT NULL DEFAULT 0;
ALTER TABLE nova_central_owner_ops.assignments
  ADD COLUMN IF NOT EXISTS responsible_agent TEXT;
ALTER TABLE nova_central_owner_ops.assignments
  ADD COLUMN IF NOT EXISTS acknowledged_at TEXT;
ALTER TABLE nova_central_owner_ops.assignments
  ADD COLUMN IF NOT EXISTS result_evidence TEXT;

CREATE INDEX IF NOT EXISTS objectives_org_owner_updated_idx
  ON nova_central_owner_ops.business_objectives (organization_id, owner_user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS acquisition_org_objective_idx
  ON nova_central_owner_ops.acquisition_pipelines (organization_id, objective_id);
CREATE INDEX IF NOT EXISTS campaigns_org_owner_updated_idx
  ON nova_central_owner_ops.marketing_campaigns (organization_id, owner_user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS execution_org_created_idx
  ON nova_central_owner_ops.execution_history (organization_id, created_at DESC);

INSERT INTO nova_central_owner_ops.schema_migrations (version)
VALUES (2)
ON CONFLICT DO NOTHING;
