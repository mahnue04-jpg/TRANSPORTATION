-- Apply ONLY to the verified Neon synthetic-rehearsal database.
-- No backfill: legacy payment evidence stays unverified, and access fails closed.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
DO $guard$
BEGIN
  IF current_database() <> 'operations_rehearsal' THEN
    RAISE EXCEPTION 'Wrong database: expected operations_rehearsal';
  END IF;
  IF to_regclass('public.marketing_website_leads') IS NULL
     OR to_regclass('public.nova_operations_customer_csv_jobs') IS NULL
     OR to_regclass('public.nova_operations_starter_payment_bindings') IS NULL
     OR to_regclass('public.nova_operations_customer_delivery_grants') IS NULL THEN
    RAISE EXCEPTION 'Expected rehearsal schema is missing';
  END IF;
END
$guard$;
ALTER TABLE public.marketing_website_leads
  ADD COLUMN IF NOT EXISTS starter_payment_intent_id varchar(128),
  ADD COLUMN IF NOT EXISTS starter_entitlement_state varchar(32);
DO $verify$
BEGIN
  IF (SELECT count(*) FROM information_schema.columns
      WHERE table_schema = 'public' AND table_name = 'marketing_website_leads'
      AND data_type = 'character varying' AND is_nullable = 'YES'
      AND ((column_name = 'starter_payment_intent_id' AND character_maximum_length = 128)
       OR (column_name = 'starter_entitlement_state' AND character_maximum_length = 32))) <> 2 THEN
    RAISE EXCEPTION 'Payment metadata schema does not match candidate';
  END IF;
END
$verify$;
COMMIT;
