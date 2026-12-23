-- Close owner-recovery login races and concurrent LIVE checkout replacement.

alter table growth_login_accounts
  add column if not exists credential_version integer not null default 1;

alter table growth_sessions
  add column if not exists credential_version integer not null default 1;

create unique index if not exists uq_pilot_checkouts_live_open_offer
  on pilot_checkouts (org_id, offer_id)
  where stripe_mode = 'LIVE'
    and status in ('open', 'complete', 'reconciled')
    and payment_status in ('unpaid', 'paid');
