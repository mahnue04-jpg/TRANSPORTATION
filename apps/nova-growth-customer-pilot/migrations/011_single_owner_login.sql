-- At most one Growth owner login. Extra owner rows are removed before the
-- unique index so a concurrent replacement cannot keep two owners.

delete from growth_sessions
where account_id in (
  select id from (
    select id,
           row_number() over (order by created_at desc, id desc) as rn
    from growth_login_accounts
    where role = 'owner'
  ) ranked
  where rn > 1
);

delete from growth_login_accounts
where role = 'owner'
  and id not in (
    select id from (
      select id,
             row_number() over (order by created_at desc, id desc) as rn
      from growth_login_accounts
      where role = 'owner'
    ) ranked
    where rn = 1
  );

create unique index if not exists uq_growth_login_accounts_one_owner
  on growth_login_accounts (role)
  where role = 'owner';
