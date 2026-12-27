-- Keep one payable or paid LIVE checkout per offer, and park superseded sessions
-- so the application can expire them in Stripe.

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
set status = case
      when checkout.payment_status = 'paid' then 'duplicate_paid'
      else 'superseded'
    end
from ranked
where checkout.id = ranked.id
  and ranked.rn > 1;

drop index if exists uq_pilot_checkouts_live_open_offer;

create unique index if not exists uq_pilot_checkouts_live_open_offer
  on pilot_checkouts (org_id, offer_id)
  where stripe_mode = 'LIVE'
    and status in ('open', 'complete', 'reconciled')
    and payment_status in ('unpaid', 'paid');
