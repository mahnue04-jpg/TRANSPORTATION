create table if not exists pilot_outreach_drafts (
  id text primary key,
  org_id text not null references pilot_accounts(org_id) on delete cascade,
  contact_id text not null references pilot_leads(id) on delete cascade,
  subject text not null,
  body text not null,
  status text not null default 'prepared',
  owner_approved_at timestamptz,
  created_at timestamptz not null default now()
);
create index if not exists ix_pilot_outreach_org on pilot_outreach_drafts (org_id, created_at desc);

create table if not exists pilot_subscriptions (
  id text primary key,
  org_id text not null references pilot_accounts(org_id) on delete cascade,
  checkout_session_id text not null,
  stripe_subscription_id text not null,
  offer_id text not null,
  status text not null,
  metadata_json jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  unique (org_id, stripe_subscription_id)
);
create index if not exists ix_pilot_subs_org on pilot_subscriptions (org_id, updated_at desc);
