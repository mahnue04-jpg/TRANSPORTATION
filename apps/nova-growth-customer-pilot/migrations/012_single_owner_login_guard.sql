-- Re-check the single-owner rule for databases that already applied the first
-- 011 draft. Do not delete an owner login to satisfy the unique index.

do $$
begin
  if (select count(*) from growth_login_accounts where role = 'owner') > 1 then
    raise exception 'multiple_owner_logins';
  end if;
end $$;

create unique index if not exists uq_growth_login_accounts_one_owner
  on growth_login_accounts (role)
  where role = 'owner';
