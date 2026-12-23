# Nova Growth Agent — customer authentication correction

America/Chicago — 2026-12-23 ~1:20 AM CT

Owner instruction: GitHub issue #542 comment `7982919451`. Release STOP remains active. No merge, deploy, live charge, credential rotation, or outreach.

## Live purchase-route findings (before this branch is deployed)

| Probe | Result |
| --- | --- |
| Public site CTAs | `https://nova-growth-pilot.apps.grok.bot/?offer=growth_website_audit_49` and `...?offer=growth_monthly_marketing_99` |
| App visibility | Public; visitors are not Grok Build signed-in |
| `GET /api/dashboard` unauthenticated | HTTP 401 `{"error":"unauthorized","reason":"missing_header"}` |
| `POST /api/checkout` unauthenticated | HTTP 401 `missing_header` |
| Homepage HTML | TEST mode banner + status `unauthorized` |
| Cron without secret | HTTP 401 `cron_unauthorized` |
| Webhook without signature | HTTP 400 |
| Health ISF self-check | `connected/operations_linked/bidirectional` true; genuine prospects 8; ops SHA `b78a49cff5ed` |
| Original public product image | `https://getamicor.com/assets/img/card-growth-agent.svg` HTTP 200 `image/svg+xml` |

Root cause: the public Growth host does not issue a Grok Build person identity (`missing_header`). Checkout and dashboard stay fail-closed, so getamicor.com buyers land on `unauthorized`. The TEST banner is the signed-out fallback, not proof that LIVE is off. Live ops echo currently reports `stripe_live_authorized:true` while Enterprise grants remain false.

Grok person identity is accepted only for private/team visibility. Public visibility was required for machine webhook/cron, and that left customer purchase without a session.

## Correction on this branch

- Growth email/password register, login, logout, and HttpOnly session cookie.
- Opaque session tokens stored hashed in Postgres/PGlite. No new App Secret.
- Customer tenants isolated from the owner CRM. Customer sessions receive HTTP 403 `owner_workspace_required` on owner APIs.
- Allowlisted owner email maps onto the existing owner tenant.
- Unauthenticated checkout remains 401. TEST banner is unchanged until a signed-in dashboard/session reports LIVE authorization.
- Website sign-in copy now points buyers to the Growth workspace.

## Local verification

- `npm test`: 83/83 pass, including negative auth, cross-tenant isolation, TEST $49/$99 checkout, webhook idempotency, session restart lookup, session-cookie priority over the simulated local viewer, owner-takeover denial, customer schedule isolation, and backup snapshot restore.
- `npm run build`: pass.
- Local production server: signed-out dashboard/checkout 401; customer register 200; customer workspace 200; customer dashboard 403; TEST checkout records unpaid $49 and $99 sessions with `customer_charged:false`.
- Browser acceptance on the rebuilt local server: signed-out sign-in form, customer register, $99 TEST checkout row, sign-out back to login mode, owner CRM hidden.
- Stripe TEST readback on Amicor Nova (`livemode:false`): paid $49 session `cs_test_a0yDLBDYMDK1kyzvjRWW2z9CT3bDEvrsOODC6F1tsY0hI1hkZXxl72kOJ6` complete/paid amount 4900; paid $99 session `cs_test_a0PfiDw2Ko9mMiOxaMt10gywsmERTvNfQGxSndB2MxcQgR71KxgjyUa9VZ` complete/paid amount 9900 with subscription `sub_1UksEsBCDlIbm4gmMs8lfWqx`. Active TEST prices include 4900 one-time and 9900/month. Live Growth price IDs are absent from TEST, as expected. No new checkout session was created and no payment was completed in this run.
- Local app checkout on this VM still used FakeStripe because the published TEST secret is not present here.
- Production rehearsal DB backup remains incomplete: this VM has no `psql`/`pg_dump`, no rehearsal connection secret, and Drive search found no encrypted rehearsal dump. Reported expiry remains Dec 23 2026 06:04 CT. No dump, restore, or production contact occurred.

## Remaining blockers

1. Release STOP: do not merge or publish until Saye and Sherita review.
2. Live `nova-growth-pilot` still runs the previous public bundle until an authorized publish.
3. After publish, migration `006_customer_auth.sql` must apply on the Growth Postgres database.
4. Owner must register the allowlisted owner email once so the existing tenant is reachable without Grok person identity.
5. Real Stripe TEST Checkout Session creation still needs the bound TEST secret on the published app; this agent did not rotate or read secret values.
6. No live charges. LIVE checkout stays gated. Automatic outreach stays off.
