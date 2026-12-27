create table if not exists pilot_owner_login_attempts (
  bucket text primary key,
  attempt_count integer not null default 0,
  window_started_at timestamptz not null default now()
);
