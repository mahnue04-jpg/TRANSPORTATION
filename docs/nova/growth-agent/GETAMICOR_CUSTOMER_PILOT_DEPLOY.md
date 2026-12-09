# getamicor.com — Nova Growth customer pilot deploy prep (#622 / #623)

No new paid infrastructure. Live billing and automatic outreach stay disabled.

## What ships on Pages (no extra spend)

- Static pilot UI: `https://getamicor.com/nova-growth/pilot/` (after Cloudflare Pages promotes this branch / main path).
- Professional metrics, tables, calendars, and activity history (no raw JSON dashboard).
- Pages alone cannot host Postgres. Configure `meta[name=nova-growth-api]` on the pilot page to point at a Growth API origin when available.

## Durable server path (reuse existing hosts)

1. **Cursor-hosted pilot (already live):** `https://nova-growth-pilot.apps.grok.bot`  
   - Declares Postgres via `apps/nova-growth-customer-pilot/cursor-app.json`.  
   - Identity-scoped accounts (`cursor/identity.js`).  
   - TEST checkout + webhook routes with FakeStripe fallback.

2. **Growth FastAPI (existing Health/Nova host when owner pins):**  
   - Endpoints under `/api/nova/growth-agent/pilot/*` including schedules, inquiry qualification, TEST checkout/webhook, and separate `$49` / `$99` acceptance evidence.  
   - Mount remains on the existing backend; do **not** rename Render service away from `amicor-health-isf`.

## Owner-only gates (exact actions)

1. Cloudflare Pages: promote/merge so `/nova-growth/pilot/` is live on `getamicor.com` (branch preview already probed on amicor-public.pages.dev).
2. Optional Growth API pin: ensure an existing free/existing Render web process serves `/api/nova/growth-agent/*` with `NOVA_GROWTH_AGENT_ENABLED=true`.
3. Stripe TEST secrets (optional, for real Checkout instead of FakeStripe): bind `STRIPE_SECRET_KEY=sk_test_…`, `STRIPE_PUBLISHABLE_KEY=pk_test_…`, `NOVA_GROWTH_STRIPE_WEBHOOK_SECRET=whsec_…` on the Cursor app and/or Render. Live keys are rejected in code.
4. Cloudflare Access remains required for `/nova-growth/owner/*` (existing owner inbox gate).
5. Do **not** enable live billing, automatic outreach, phone spend, or VoiceLedger production changes.

## Cron for independent two-hour windows

When a Growth API host is available, schedule (existing host cron / free external ping):

```text
0 */2 * * *  POST /api/nova/growth-agent/pilot/schedules/tick
```

Manual/forced ticks remain available for supervised verification.
