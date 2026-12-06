-- Review and apply only to an explicitly approved Operations database.
-- Pass the expected database name through psql -v expected_database=...
-- Never derive ownership from legacy email or public source metadata.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
SELECT set_config('nova.expected_operations_database', :'expected_database', true);
DO $guard$
BEGIN
  IF current_database() <> current_setting('nova.expected_operations_database')
     OR to_regclass('public.marketing_website_leads') IS NULL THEN
    RAISE EXCEPTION 'Unexpected database or missing Operations lead table';
  END IF;
END
$guard$;
ALTER TABLE public.marketing_website_leads
  ADD COLUMN IF NOT EXISTS operations_buyer_user_id varchar(64),
  ADD COLUMN IF NOT EXISTS operations_buyer_org_id varchar(64);
CREATE TABLE IF NOT EXISTS public.nova_operations_email_proofs (
  user_id varchar(64) PRIMARY KEY,
  organization_id varchar(64) NOT NULL,
  email varchar(320) NOT NULL,
  auth_version integer NOT NULL,
  token_hash varchar(64),
  issued_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL,
  verified_at timestamptz
);
DO $verify$
BEGIN
  IF (SELECT count(*) FROM information_schema.columns
      WHERE table_schema = 'public' AND table_name = 'marketing_website_leads'
        AND column_name IN ('operations_buyer_user_id', 'operations_buyer_org_id')
        AND data_type = 'character varying' AND character_maximum_length = 64
        AND is_nullable = 'YES') <> 2 THEN
    RAISE EXCEPTION 'Buyer identity schema mismatch';
  END IF;
END
$verify$;
COMMIT;
