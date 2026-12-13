-- Outreach consent + commercial taxonomy audit columns.
alter table pilot_leads
  add column if not exists outreach_consent boolean not null default false;
alter table pilot_leads
  add column if not exists contact_email_published boolean not null default false;
alter table pilot_leads
  add column if not exists organization_verified boolean not null default false;

-- Follow-up suppressions keep the row for audit (status change only).
-- No destructive deletes.
