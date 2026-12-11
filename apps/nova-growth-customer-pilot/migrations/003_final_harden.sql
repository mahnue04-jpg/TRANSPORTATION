-- Public-source verification + fictional correction audit columns on leads.
alter table pilot_leads
  add column if not exists public_source_id text;
alter table pilot_leads
  add column if not exists public_source_url text;
alter table pilot_leads
  add column if not exists public_source_verified_at timestamptz;
alter table pilot_leads
  add column if not exists prospect_kind_corrected_at timestamptz;

-- Collapse duplicate active outreach drafts before the unique index
-- (hosted builds apply this against live Postgres; duplicates would fail CREATE UNIQUE INDEX).
with ranked as (
  select
    id,
    row_number() over (
      partition by org_id, contact_id
      order by created_at desc, id desc
    ) as rn
  from pilot_outreach_drafts
  where status in ('prepared', 'owner_approved_ready_to_send')
)
delete from pilot_outreach_drafts d
using ranked r
where d.id = r.id
  and r.rn > 1;

-- One active outreach draft per contact (prevents duplicate prepare).
create unique index if not exists ux_pilot_outreach_active_contact
  on pilot_outreach_drafts (org_id, contact_id)
  where status in ('prepared', 'owner_approved_ready_to_send');
