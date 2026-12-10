-- Commercial launch: LIVE checkout isolation + outreach delivery receipts.
alter table pilot_checkouts
  add column if not exists stripe_mode text not null default 'TEST';

alter table pilot_outreach_drafts
  add column if not exists delivery_status text not null default 'not_sent';

alter table pilot_outreach_drafts
  add column if not exists delivery_provider text;

alter table pilot_outreach_drafts
  add column if not exists delivery_reference text;

alter table pilot_outreach_drafts
  add column if not exists delivered_at timestamptz;

alter table pilot_outreach_drafts
  add column if not exists delivery_meta_json jsonb not null default '{}'::jsonb;

create index if not exists ix_pilot_checkouts_stripe_mode
  on pilot_checkouts (org_id, stripe_mode, created_at desc);

create index if not exists ix_pilot_outreach_delivery
  on pilot_outreach_drafts (org_id, delivery_status, created_at desc);
