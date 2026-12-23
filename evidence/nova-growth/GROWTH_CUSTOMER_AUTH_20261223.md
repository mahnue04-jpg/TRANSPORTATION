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

- `npm test`: 88/88 pass, including negative auth, cross-tenant isolation, TEST $49/$99 checkout, webhook idempotency, session restart lookup, session-cookie priority over the simulated local viewer, owner-takeover denial, reserved owner-email registration, preclaimed login recovery, simulated/unverified owner-setup denial, customer schedule isolation, LIVE fail-closed checkout, simulated checkout recovery, expired-row checkout capacity, and backup snapshot restore.
- `npm run build`: pass.
- Local production server: signed-out dashboard/checkout stay fail-closed on the published host. Allowlisted public registration returns `owner_email_reserved`. Customer register 200; customer workspace 200; customer dashboard 403; TEST checkout records unpaid $49 and $99 sessions with `customer_charged:false` and `simulation_only:true`. LIVE checkout returns 403 `live_stripe_not_authorized`.
- Browser acceptance on the rebuilt local server: signed-out sign-in form; customer register; simulated $49/$99 checkout stays on the workspace and does not open `checkout.stripe.com`; failed `checkout=success` return still loads the customer workspace, keeps the reconcile error and return URL, and offers Retry payment confirmation; sign-out returns to login mode with owner CRM hidden.
- Stripe TEST readback on Amicor Nova (`livemode:false`): paid $49 session `cs_test_a0yDLBDYMDK1kyzvjRWW2z9CT3bDEvrsOODC6F1tsY0hI1hkZXxl72kOJ6` complete/paid amount 4900; paid $99 session `cs_test_a0PfiDw2Ko9mMiOxaMt10gywsmERTvNfQGxSndB2MxcQgR71KxgjyUa9VZ` complete/paid amount 9900 with subscription `sub_1UksEsBCDlIbm4gmMs8lfWqx` status `active`. Active TEST prices include `price_1UdwuEBCDlIbm4gm4Ggt7nuI` 4900 one-time and `price_1UekvQBCDlIbm4gm9O2BoBIF` 9900/month. Live Growth price IDs `price_1Ukx9cBCDlIbm4gm4mUTrumi` and `price_1UkxAABCDlIbm4gmzA065cYd` are absent from TEST. No new checkout session was created and no payment was completed in this run.
- Local app checkout on this VM still used FakeStripe because the published TEST secret is not present here. Bound app secret names include `STRIPE_SECRET_KEY`; values were not read or rotated.
- Production rehearsal DB backup remains incomplete: this VM has no `psql`/`pg_dump`/Docker, no rehearsal connection secret, and Drive/Dropbox search found no encrypted rehearsal dump. Reported expiry remains Dec 23 2026 06:04 CT. No dump, restore, or production contact occurred.

## Remaining blockers

1. Release STOP: do not merge or publish until Saye and Sherita review.
2. Live `nova-growth-pilot` still runs the previous public bundle until an authorized publish.
3. After publish, migrations `006_customer_auth.sql`, `007_auth_checkout_hardening.sql`, and `008_live_checkout_index_repair.sql` must apply on the Growth Postgres database.
4. Owner password setup still requires a verified Grok owner identity with a verified email matching the allowlist. Public registration of that email is reserved.
5. Real Stripe TEST Checkout Session creation still needs the bound TEST secret on the published app; this agent did not rotate or read secret values.
6. Production rehearsal backup/restore is still blocked on this VM.
7. No live charges. LIVE checkout stays gated. Automatic outreach stays off.

## Owner authentication verification

- Live published host `nova-growth-pilot` still runs the previous bundle: `GET /api/auth/session` and `POST /api/auth/owner-setup` return 404; unauthenticated dashboard/checkout/version return 401 `missing_header`.
- Local rebuilt host with `CURSOR_APP_ID` set: unauthenticated owner-setup, dashboard, and checkout return 401 `missing_header`.
- Allowlisted public registration returns 403 `owner_email_reserved`.
- Owner setup rejects simulated identity, unverified email, and email mismatch. Verified allowlisted Grok identity is required before privileged registration.
- Customer sessions remain 403 `owner_workspace_required` on owner CRM APIs.

## Deployment procedure (do not execute while Release STOP is active)

1. Obtain written approval from Saye and Sherita.
2. Confirm production rehearsal backup/restore evidence, or record an explicit owner waiver.
3. Confirm exact-head CI on the approved commit.
4. Keep `NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED` off and automatic outreach off.
5. Publish the approved Growth commit only. Do not rotate secrets.
6. Confirm build logs show migrations `006`, `007`, and `008` applied, or `migrate: up to date` after those files are present in `schema_migrations`.
7. Probe unauthenticated `/api/dashboard`, `/api/checkout`, and `/api/auth/owner-setup` and confirm fail-closed responses.
8. Register one customer test account on the published host and confirm owner CRM stays hidden.
9. Complete owner password setup only with a verified Grok owner identity whose email matches the allowlist.
10. Keep LIVE charges off until a separate owner authorization.

## Rollback procedure

1. Stop further publish attempts.
2. Republish the previously live Growth bundle. Do not drop `growth_login_accounts`, `growth_sessions`, or checkout tables.
3. Leave additive migrations in place. Application rollback does not reverse schema.
4. Confirm unauthenticated checkout remains 401 and the previous public purchase page is restored.
5. Do not enable LIVE charges or outreach during rollback.
6. Record the rolled-back SHA and the reason.
