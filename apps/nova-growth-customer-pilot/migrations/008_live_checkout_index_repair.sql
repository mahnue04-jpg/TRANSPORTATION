-- Repair the LIVE checkout unique index if 007 already applied with the broader predicate.

with ranked as (
  select id,
         row_number() over (
           partition by org_id, offer_id
           order by
             case when payment_status = 'paid' then 0 else 1 end,
             created_at desc,
             id desc
         ) as rn
  from pilot_checkouts
  where stripe_mode = 'LIVE'
    and status in ('open', 'complete', 'reconciled')
    and payment_status in ('unpaid', 'paid')
)
update pilot_checkouts as checkout
set status = 'superseded',
    payment_status = case
      when checkout.payment_status = 'paid' then checkout.payment_status
      else 'unpaid'
    end
from ranked
where checkout.id = ranked.id
  and ranked.rn > 1
  and checkout.payment_status <> 'paid';

-- Extra paid rows must leave the unique set, including reconciled purchases.
with ranked_paid as (
  select id,
         row_number() over (
           partition by org_id, offer_id
           order by created_at desc, id desc
         ) as rn
  from pilot_checkouts
  where stripe_mode = 'LIVE'
    and status in ('open', 'complete', 'reconciled')
    and payment_status = 'paid'
)
update pilot_checkouts as checkout
set status = 'duplicate_paid'
from ranked_paid
where checkout.id = ranked_paid.id
  and ranked_paid.rn > 1;

drop index if exists uq_pilot_checkouts_live_open_offer;

create unique index if not exists uq_pilot_checkouts_live_open_offer
  on pilot_checkouts (org_id, offer_id)
  where stripe_mode = 'LIVE'
    and status in ('open', 'complete', 'reconciled')
    and payment_status in ('unpaid', 'paid');
