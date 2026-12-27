-- Customer and owner password sessions for the public Growth workspace.
-- Grok Build person identity is not issued on public apps, so purchase and
-- owner access need an application session that still fails closed.

alter table pilot_accounts
  add column if not exists owner_email text;

alter table pilot_accounts
  add column if not exists account_role text not null default 'owner';

create index if not exists ix_pilot_accounts_owner_email
  on pilot_accounts (lower(owner_email))
  where owner_email is not null and owner_email <> '';

create table if not exists growth_login_accounts (
  id text primary key,
  email text not null,
  password_hash text not null,
  role text not null check (role in ('owner', 'customer')),
  org_id text not null references pilot_accounts(org_id) on delete cascade,
  owner_sub text not null,
  created_at timestamptz not null default now()
);

create unique index if not exists uq_growth_login_accounts_email
  on growth_login_accounts (lower(email));

create index if not exists ix_growth_login_accounts_org
  on growth_login_accounts (org_id, role);

create table if not exists growth_sessions (
  id text primary key,
  account_id text not null references growth_login_accounts(id) on delete cascade,
  token_hash text not null unique,
  expires_at timestamptz not null,
  created_at timestamptz not null default now()
);

create index if not exists ix_growth_sessions_account
  on growth_sessions (account_id, expires_at desc);
