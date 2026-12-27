-- At most one Growth owner login. If more than one owner row exists, fail
-- closed instead of keeping an arbitrary login.

do $$
begin
  if (select count(*) from growth_login_accounts where role = 'owner') > 1 then
    raise exception 'multiple_owner_logins';
  end if;
end $$;

create unique index if not exists uq_growth_login_accounts_one_owner
  on growth_login_accounts (role)
  where role = 'owner';
