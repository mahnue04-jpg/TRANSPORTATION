-- Re-park unpaid LIVE rows that 007/008 marked expired locally without expiring
-- the Stripe Checkout Session. The application expires superseded sessions.

update pilot_checkouts
set status = 'superseded'
where stripe_mode = 'LIVE'
  and status = 'expired'
  and payment_status <> 'paid'
  and session_id like 'cs_live_%';
