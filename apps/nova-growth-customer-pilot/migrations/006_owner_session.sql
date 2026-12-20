alter table pilot_accounts add column if not exists owner_email text;

create table if not exists pilot_owner_sessions (
  token_hash text primary key,
  owner_sub text not null,
  email text not null,
  expires_at timestamptz not null,
  created_at timestamptz not null default now()
);

create index if not exists idx_pilot_owner_sessions_owner
  on pilot_owner_sessions (owner_sub);

create table if not exists pilot_app_secrets (
  name text primary key,
  value text not null,
  created_at timestamptz not null default now()
);
