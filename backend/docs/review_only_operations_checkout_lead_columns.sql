-- REVIEW CANDIDATE ONLY. Do not execute until the owner approves this migration.
-- No automatic application. Do not run from application startup.
-- Additive nullable columns only. No table rewrite, row update, drop, rename, or privilege change.
-- Does not rerun the seven-table fulfillment migration and does not reset any data.
-- Execute only via psql with ON_ERROR_STOP=1 against the reviewed production target.
--
-- Production procedure, after a current backup of database amicor is confirmed:
-- 1. Read-only precheck. The column query must return zero rows, and
--    marketing_website_leads must already contain starter_paid_session_id.
--    Use pg_attribute so a restricted role cannot hide an existing column:
--      SELECT a.attname
--      FROM pg_attribute a
--      JOIN pg_class c ON c.oid = a.attrelid
--      JOIN pg_namespace n ON n.oid = c.relnamespace
--      WHERE n.nspname = 'public' AND c.relname = 'marketing_website_leads'
--        AND a.attname IN ('starter_payment_intent_id', 'starter_entitlement_state')
--        AND a.attnum > 0 AND NOT a.attisdropped;
--      SELECT count(*) AS lead_rows FROM marketing_website_leads;
-- 2. Run this file in one session:
--      psql "$REVIEWED_PRODUCTION_URL" -v ON_ERROR_STOP=1 -f backend/docs/review_only_operations_checkout_lead_columns.sql
-- 3. Read-only postcheck. The two columns must be nullable character varying,
--    lead_rows must equal the precheck count, and every existing value in the
--    two new columns must be null.
-- This file does not enable public sales, change Stripe credentials, or deploy
-- application code. Deploy the Operations customer Starter authorization only
-- after this migration commits, and leave customer sales disabled until all
-- four checkout paths have been verified.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
SET LOCAL search_path = public, pg_catalog;
DO $guard$
DECLARE
    intent_type text;
    state_type text;
    intent_not_null boolean;
    state_not_null boolean;
BEGIN
    IF current_database() <> 'amicor' THEN
        RAISE EXCEPTION 'Unexpected database name; stop for review';
    END IF;
    IF to_regclass('public.marketing_website_leads') IS NULL THEN
        RAISE EXCEPTION 'marketing_website_leads is absent; stop for review';
    END IF;
    SELECT format_type(a.atttypid, a.atttypmod), a.attnotnull
      INTO intent_type, intent_not_null
      FROM pg_attribute a
      JOIN pg_class c ON c.oid = a.attrelid
      JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public'
       AND c.relname = 'marketing_website_leads'
       AND a.attname = 'starter_payment_intent_id'
       AND a.attnum > 0
       AND NOT a.attisdropped;
    SELECT format_type(a.atttypid, a.atttypmod), a.attnotnull
      INTO state_type, state_not_null
      FROM pg_attribute a
      JOIN pg_class c ON c.oid = a.attrelid
      JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public'
       AND c.relname = 'marketing_website_leads'
       AND a.attname = 'starter_entitlement_state'
       AND a.attnum > 0
       AND NOT a.attisdropped;
    IF intent_type IS NOT NULL AND (intent_type <> 'character varying(128)' OR intent_not_null) THEN
        RAISE EXCEPTION 'starter_payment_intent_id has an unexpected definition; stop for review';
    END IF;
    IF state_type IS NOT NULL AND (state_type <> 'character varying(32)' OR state_not_null) THEN
        RAISE EXCEPTION 'starter_entitlement_state has an unexpected definition; stop for review';
    END IF;
END $guard$;
ALTER TABLE marketing_website_leads
    ADD COLUMN IF NOT EXISTS starter_payment_intent_id VARCHAR(128);
ALTER TABLE marketing_website_leads
    ADD COLUMN IF NOT EXISTS starter_entitlement_state VARCHAR(32);
COMMIT;
