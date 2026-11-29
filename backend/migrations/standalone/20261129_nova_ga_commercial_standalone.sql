-- Standalone production equivalent of Alembic revision 20261129_nova_ga_commercial.
-- Creates only the three Growth commercial tables. The approved revision defines
-- no foreign keys. This script does not insert, update, or delete alembic_version
-- and does not alter Nova Operations tables.
--
-- Apply only inside one approved window, against database amicor on amicor-prod.
-- Public Growth sales stay disabled.

BEGIN;

SET LOCAL search_path TO public;

DO $$
DECLARE
    stamp_count integer;
    stamp text;
BEGIN
    IF current_database() <> 'amicor' THEN
        RAISE EXCEPTION 'standalone Growth migration only runs on the amicor database';
    END IF;
    IF to_regclass('public.alembic_version') IS NULL THEN
        RAISE EXCEPTION 'alembic_version is absent';
    END IF;
    SELECT COUNT(*), MIN(version_num)
      INTO stamp_count, stamp
      FROM alembic_version;
    IF stamp_count <> 1 OR stamp <> '20260918_nova_v3_live_infrastructure' THEN
        RAISE EXCEPTION 'production Alembic stamp is not the expected single revision';
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS nova_ga_customer_subscriptions (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    actor_user_id VARCHAR(36) NOT NULL,
    package VARCHAR(40) NOT NULL,
    product VARCHAR(80) NOT NULL,
    status VARCHAR(20) NOT NULL,
    amount_cents INTEGER NOT NULL,
    currency VARCHAR(3) NOT NULL DEFAULT 'usd',
    pricing_status VARCHAR(40) NOT NULL,
    stripe_price_id VARCHAR(128),
    stripe_called BOOLEAN NOT NULL DEFAULT false,
    charge BOOLEAN NOT NULL DEFAULT false,
    paid BOOLEAN NOT NULL DEFAULT false,
    livemode BOOLEAN NOT NULL DEFAULT false,
    stripe_checkout_session_id VARCHAR(128),
    stripe_subscription_id VARCHAR(128),
    stripe_customer_id VARCHAR(64),
    payload_json JSON NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL
);

CREATE TABLE IF NOT EXISTS nova_ga_growth_payment_events (
    id VARCHAR(36) PRIMARY KEY,
    stripe_event_id VARCHAR(128) NOT NULL,
    event_type VARCHAR(80) NOT NULL,
    organization_id VARCHAR(36),
    result VARCHAR(40) NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT uq_nova_ga_growth_event UNIQUE (stripe_event_id)
);

CREATE TABLE IF NOT EXISTS nova_ga_website_inquiries (
    id VARCHAR(36) PRIMARY KEY,
    organization_id VARCHAR(36) NOT NULL,
    source_key VARCHAR(300) NOT NULL,
    name VARCHAR(120) NOT NULL,
    email VARCHAR(254) NOT NULL DEFAULT '',
    company VARCHAR(160) NOT NULL DEFAULT '',
    product VARCHAR(80) NOT NULL DEFAULT '',
    message VARCHAR(2000) NOT NULL DEFAULT '',
    source VARCHAR(40) NOT NULL DEFAULT 'owner_review',
    consent BOOLEAN NOT NULL DEFAULT false,
    is_synthetic BOOLEAN NOT NULL DEFAULT true,
    status VARCHAR(20) NOT NULL DEFAULT 'needs_review',
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    CONSTRAINT uq_nova_ga_inquiry_org_key UNIQUE (organization_id, source_key)
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'nova_ga_customer_subscriptions'
          AND column_name = 'stripe_checkout_session_id'
    ) THEN
        ALTER TABLE nova_ga_customer_subscriptions ADD COLUMN stripe_checkout_session_id VARCHAR(128);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'nova_ga_customer_subscriptions'
          AND column_name = 'stripe_subscription_id'
    ) THEN
        ALTER TABLE nova_ga_customer_subscriptions ADD COLUMN stripe_subscription_id VARCHAR(128);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'nova_ga_customer_subscriptions'
          AND column_name = 'stripe_customer_id'
    ) THEN
        ALTER TABLE nova_ga_customer_subscriptions ADD COLUMN stripe_customer_id VARCHAR(64);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'nova_ga_website_inquiries'
          AND column_name = 'email'
    ) THEN
        ALTER TABLE nova_ga_website_inquiries ADD COLUMN email VARCHAR(254);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'nova_ga_website_inquiries'
          AND column_name = 'company'
    ) THEN
        ALTER TABLE nova_ga_website_inquiries ADD COLUMN company VARCHAR(160);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'nova_ga_website_inquiries'
          AND column_name = 'product'
    ) THEN
        ALTER TABLE nova_ga_website_inquiries ADD COLUMN product VARCHAR(80);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'nova_ga_website_inquiries'
          AND column_name = 'message'
    ) THEN
        ALTER TABLE nova_ga_website_inquiries ADD COLUMN message VARCHAR(2000);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'nova_ga_website_inquiries'
          AND column_name = 'source'
    ) THEN
        ALTER TABLE nova_ga_website_inquiries ADD COLUMN source VARCHAR(40);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'uq_nova_ga_growth_event'
          AND conrelid = 'public.nova_ga_growth_payment_events'::regclass
    ) THEN
        ALTER TABLE nova_ga_growth_payment_events
            ADD CONSTRAINT uq_nova_ga_growth_event UNIQUE (stripe_event_id);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'uq_nova_ga_inquiry_org_key'
          AND conrelid = 'public.nova_ga_website_inquiries'::regclass
    ) THEN
        ALTER TABLE nova_ga_website_inquiries
            ADD CONSTRAINT uq_nova_ga_inquiry_org_key UNIQUE (organization_id, source_key);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS ix_nova_ga_subscription_org
    ON nova_ga_customer_subscriptions (organization_id, created_at);

CREATE INDEX IF NOT EXISTS ix_nova_ga_inquiry_org
    ON nova_ga_website_inquiries (organization_id, status);

COMMIT;
