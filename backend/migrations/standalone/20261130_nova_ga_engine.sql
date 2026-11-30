-- Isolated Growth Engine tables for issue #592.
-- Apply this file by itself. Do not run Alembic upgrade and do not stamp
-- alembic_version. Nova Operations, Health, Stripe, and existing customer rows stay.
--
-- Production gate: set NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED=true only for
-- the session that applies this file, then unset it.
-- require host dpg-d8uvfcugvqtc73bkgj10-a
-- reject host dpg-dbqv7mmtlv9c73d7tnb0-a
--
-- One transaction. A failed check or statement aborts the transaction, so new
-- tables are not left behind and existing rows are not modified.

BEGIN;

DO $guard$
BEGIN
  IF current_database() IS DISTINCT FROM 'amicor' THEN
    RAISE EXCEPTION 'Growth engine migration refused: database identity is not production amicor';
  END IF;
  IF current_database() = 'nova_ga_490_dispos' THEN
    RAISE EXCEPTION 'Growth engine migration refused: staging database must stay untouched';
  END IF;
  IF (SELECT COUNT(*) FROM alembic_version) <> 1
     OR (SELECT COUNT(*) FROM alembic_version WHERE version_num = '20260918_nova_v3_live_infrastructure') <> 1 THEN
    RAISE EXCEPTION 'Growth engine migration refused: Alembic stamp must be exactly 20260918_nova_v3_live_infrastructure';
  END IF;
END
$guard$;

CREATE TABLE IF NOT EXISTS nova_ga_engine_settings (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    pilot VARCHAR(40) NOT NULL DEFAULT '',
    services_json JSON NOT NULL,
    ideal_customers_json JSON NOT NULL,
    geography_json JSON NOT NULL,
    daily_cap INTEGER NOT NULL DEFAULT 20,
    approved_channels_json JSON NOT NULL,
    quiet_hours_json JSON NOT NULL,
    spending_limit_usd FLOAT NOT NULL DEFAULT 0,
    external_actions_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    emergency_paused BOOLEAN NOT NULL DEFAULT FALSE,
    controls_json JSON NOT NULL,
    suppression_json JSON NOT NULL,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    CONSTRAINT uq_nova_ga_engine_settings_org UNIQUE (organization_id)
);

CREATE TABLE IF NOT EXISTS nova_ga_engine_prospects (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    company_name VARCHAR(200) NOT NULL,
    title VARCHAR(200) NOT NULL,
    source_url VARCHAR(500) NOT NULL,
    source_name VARCHAR(120) NOT NULL DEFAULT '',
    location VARCHAR(120) NOT NULL DEFAULT '',
    country VARCHAR(8) NOT NULL DEFAULT '',
    summary VARCHAR(500) NOT NULL DEFAULT '',
    email VARCHAR(254) NOT NULL DEFAULT '',
    score INTEGER NOT NULL DEFAULT 0,
    fit_reason VARCHAR(80) NOT NULL DEFAULT '',
    priority VARCHAR(20) NOT NULL DEFAULT 'none',
    status VARCHAR(40) NOT NULL DEFAULT 'discovered',
    contact_id VARCHAR(36),
    inbound BOOLEAN NOT NULL DEFAULT FALSE,
    work_result VARCHAR(40) NOT NULL DEFAULT '',
    reply_text VARCHAR(500) NOT NULL DEFAULT '',
    reply_class VARCHAR(40) NOT NULL DEFAULT '',
    actions_applied BOOLEAN NOT NULL DEFAULT FALSE,
    appointment_id VARCHAR(36),
    is_synthetic BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    CONSTRAINT uq_nova_ga_engine_prospect_fp UNIQUE (organization_id, fingerprint)
);

CREATE INDEX IF NOT EXISTS ix_nova_ga_engine_prospect_org
    ON nova_ga_engine_prospects (organization_id, status);

CREATE TABLE IF NOT EXISTS nova_ga_engine_outreach (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    prospect_id VARCHAR(36) NOT NULL,
    kind VARCHAR(40) NOT NULL DEFAULT 'initial',
    channel VARCHAR(20) NOT NULL DEFAULT 'email',
    body TEXT NOT NULL DEFAULT '',
    status VARCHAR(40) NOT NULL DEFAULT 'blocked_unauthorized',
    scheduled_for TIMESTAMP,
    messages_sent BOOLEAN NOT NULL DEFAULT FALSE,
    attempt_number INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    created_at TIMESTAMP NOT NULL,
    CONSTRAINT uq_nova_ga_engine_outreach_kind UNIQUE (organization_id, prospect_id, kind)
);

CREATE TABLE IF NOT EXISTS nova_ga_engine_proposals (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    prospect_id VARCHAR(36) NOT NULL,
    summary VARCHAR(500) NOT NULL,
    status VARCHAR(40) NOT NULL DEFAULT 'owner_approval_required',
    price_approved BOOLEAN NOT NULL DEFAULT FALSE,
    charge BOOLEAN NOT NULL DEFAULT FALSE,
    handoff_status VARCHAR(40) NOT NULL DEFAULT 'not_requested',
    created_at TIMESTAMP NOT NULL,
    CONSTRAINT uq_nova_ga_engine_proposal_prospect UNIQUE (organization_id, prospect_id)
);

CREATE TABLE IF NOT EXISTS nova_ga_engine_runs (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    window_key VARCHAR(40) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    attempt_number INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    result_json JSON NOT NULL,
    error_code VARCHAR(80) NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    CONSTRAINT uq_nova_ga_engine_run_window UNIQUE (organization_id, window_key)
);

DO $guard$
BEGIN
  IF current_database() IS DISTINCT FROM 'amicor' THEN
    RAISE EXCEPTION 'Growth engine migration aborted: database identity changed during apply';
  END IF;
  IF (SELECT COUNT(*) FROM alembic_version) <> 1
     OR (SELECT COUNT(*) FROM alembic_version WHERE version_num = '20260918_nova_v3_live_infrastructure') <> 1 THEN
    RAISE EXCEPTION 'Growth engine migration aborted: Alembic stamp must be exactly 20260918_nova_v3_live_infrastructure';
  END IF;
END
$guard$;

COMMIT;
