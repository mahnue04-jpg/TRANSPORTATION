-- Least-privilege app role for Central Intelligence owner-ops (staging only).
-- Database: nova_central_intelligence_staging
-- Run as nova_commerce_staging_provisioner after schema migration.
-- Set the role password in Neon console (or ALTER ROLE ... PASSWORD) — never commit secrets.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nova_central_owner_ops_app') THEN
    CREATE ROLE nova_central_owner_ops_app LOGIN;
  END IF;
END$$;

GRANT CONNECT ON DATABASE nova_central_intelligence_staging TO nova_central_owner_ops_app;
GRANT USAGE ON SCHEMA nova_central_owner_ops TO nova_central_owner_ops_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA nova_central_owner_ops TO nova_central_owner_ops_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA nova_central_owner_ops
  GRANT SELECT, INSERT, UPDATE ON TABLES TO nova_central_owner_ops_app;
REVOKE CREATE ON SCHEMA nova_central_owner_ops FROM nova_central_owner_ops_app;
-- Intentionally no DELETE / TRUNCATE / DDL privileges.
