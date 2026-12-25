create table if not exists pilot_accounts (
  owner_sub text primary key,
  org_id text not null unique,
  business_name text not null default 'Supervised Growth Pilot',
  killed boolean not null default false,
  created_at timestamptz not null default now()
);

create table if not exists pilot_leads (
  id text primary key,
  org_id text not null references pilot_accounts(org_id) on delete cascade,
  name text not null,
  email text not null,
  company text not null default '',
  lead_state text not null default 'qualified',
  source text not null default 'pilot_discovery',
  is_synthetic boolean not null default false,
  do_not_contact boolean not null default false,
  created_at timestamptz not null default now()
);
create unique index if not exists uq_pilot_leads_org_email on pilot_leads (org_id, email);
create index if not exists ix_pilot_leads_org on pilot_leads (org_id, created_at);

create table if not exists pilot_runs (
  id text primary key,
  org_id text not null references pilot_accounts(org_id) on delete cascade,
  window_kind text not null,
  status text not null,
  summary_json jsonb not null default '{}'::jsonb,
  started_at timestamptz not null default now(),
  planned_end_at timestamptz
);
create index if not exists ix_pilot_runs_org on pilot_runs (org_id, started_at desc);

create table if not exists pilot_schedules (
  org_id text not null references pilot_accounts(org_id) on delete cascade,
  window_kind text not null,
  enabled boolean not null default true,
  last_started_at timestamptz,
  next_due_at timestamptz,
  last_run_id text,
  primary key (org_id, window_kind)
);

create table if not exists pilot_appointments (
  id text primary key,
  org_id text not null references pilot_accounts(org_id) on delete cascade,
  contact_id text not null references pilot_leads(id) on delete cascade,
  starts_at timestamptz not null,
  status text not null default 'booked',
  created_at timestamptz not null default now()
);
create index if not exists ix_pilot_appts_org on pilot_appointments (org_id, starts_at);

create table if not exists pilot_feedback (
  id text primary key,
  org_id text not null references pilot_accounts(org_id) on delete cascade,
  contact_id text not null references pilot_leads(id) on delete cascade,
  score int not null,
  comment text not null default '',
  repeat_intent boolean not null default false,
  created_at timestamptz not null default now()
);

create table if not exists pilot_followups (
  id text primary key,
  org_id text not null references pilot_accounts(org_id) on delete cascade,
  contact_id text not null references pilot_leads(id) on delete cascade,
  due_at timestamptz not null,
  status text not null default 'scheduled',
  reason text not null,
  created_at timestamptz not null default now()
);

create table if not exists pilot_acceptance (
  id text primary key,
  org_id text not null references pilot_accounts(org_id) on delete cascade,
  offer_id text not null,
  evidence_key text not null,
  status text not null,
  scorecard_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (org_id, offer_id, evidence_key)
);

create table if not exists pilot_checkouts (
  id text primary key,
  org_id text not null references pilot_accounts(org_id) on delete cascade,
  offer_id text not null,
  session_id text not null,
  status text not null default 'open',
  payment_status text not null default 'unpaid',
  amount_total int not null,
  simulation_only boolean not null default true,
  webhook_event_id text,
  metadata_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (org_id, session_id)
);

create table if not exists pilot_activity (
  id text primary key,
  org_id text not null references pilot_accounts(org_id) on delete cascade,
  kind text not null,
  title text not null,
  detail_json jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists ix_pilot_activity_org on pilot_activity (org_id, created_at desc);
