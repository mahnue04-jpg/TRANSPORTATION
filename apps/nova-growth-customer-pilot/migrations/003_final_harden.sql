-- One active outreach draft per contact (prevents duplicate prepare).
create unique index if not exists ux_pilot_outreach_active_contact
  on pilot_outreach_drafts (org_id, contact_id)
  where status in ('prepared', 'owner_approved_ready_to_send');

-- Public-source verification + fictional correction audit columns on leads.
alter table pilot_leads
  add column if not exists public_source_id text,
  add column if not exists public_source_url text,
  add column if not exists public_source_verified_at timestamptz,
  add column if not exists prospect_kind_corrected_at timestamptz;
