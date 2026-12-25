# Nova Growth Agent — customer authentication correction

America/Chicago — 2026-12-23 ~2:15 AM CT

Owner instruction: GitHub issue #542 comment `7982919451`. Functional commit `f398f7d993c9fe0cbff22b69c3c2713dbd7aa672`. Release STOP remains active. No merge, deploy, live charge, credential rotation, or outreach.

## Live purchase-route findings (before this branch is deployed)

| Probe | Result |
| --- | --- |
| Public site CTAs | `https://nova-growth-pilot.apps.grok.bot/?offer=growth_website_audit_49` and `...?offer=growth_monthly_marketing_99` |
| App visibility | Public; visitors are not Grok Build signed-in |
| `GET /api/dashboard` unauthenticated | HTTP 401 `{"error":"unauthorized","reason":"missing_header"}` |
| `POST /api/checkout` unauthenticated | HTTP 401 `missing_header` |
| Homepage HTML | TEST mode banner + status `unauthorized` |
| `GET /api/auth/session` and `POST /api/auth/owner-setup` | HTTP 404 on the published host; this branch is not published |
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
- LIVE checkout keeps one paid or payable row per offer, including reconciled purchases. Extra unpaid LIVE sessions are parked and expired in Stripe on the next LIVE checkout. A later payment on a superseded session is recorded as `duplicate_paid` when another paid row already exists.

## Local verification

- `npm test`: 90/90 pass, including negative auth, cross-tenant isolation, TEST $49/$99 checkout, webhook idempotency, session restart lookup, session-cookie priority over the simulated local viewer, owner-takeover denial, reserved owner-email registration, preclaimed login recovery, simulated/unverified owner-setup denial, customer schedule isolation, LIVE fail-closed checkout, simulated checkout recovery, expired-row checkout capacity, parked-row checkout capacity, backup snapshot restore, and the LIVE paid-guard migration rehearsal. A duplicate LIVE payment return now finishes as `duplicate_live_payment` and does not retry fulfillment.
- `npm run build`: pass.
- Local production server with `CURSOR_APP_ID` set: unauthenticated session returns authenticated false; owner-setup, dashboard, and checkout return 401 `missing_header`. Allowlisted public registration returns 403 `owner_email_reserved`. Customer register 200; customer workspace 200; customer dashboard 403 `owner_workspace_required`; logout returns the prior cookie to 401. TEST checkout records unpaid $49 and $99 sessions with `customer_charged:false` and `simulation_only:true`. LIVE checkout returns 403 `live_stripe_not_authorized`.
- Browser acceptance on the earlier rebuilt local server: signed-out sign-in form; customer register; simulated $49/$99 checkout stays on the workspace and does not open a payable Stripe session; failed `checkout=success` return still loads the customer workspace, keeps the reconcile error and return URL, and offers Retry payment confirmation; sign-out returns to login mode with owner CRM hidden.
- Stripe TEST readback on Amicor Nova (`livemode:false`): paid $49 session `cs_test_a0yDLBDYMDK1kyzvjRWW2z9CT3bDEvrsOODC6F1tsY0hI1hkZXxl72kOJ6` complete/paid amount 4900; paid $99 session `cs_test_a0PfiDw2Ko9mMiOxaMt10gywsmERTvNfQGxSndB2MxcQgR71KxgjyUa9VZ` complete/paid amount 9900 with subscription `sub_1UksEsBCDlIbm4gmMs8lfWqx` status `active`. No new checkout session was created and no payment was completed in this run.
- Local app checkout on this VM still used FakeStripe because the published TEST secret is not present here. Bound app secret names include `STRIPE_SECRET_KEY`; values were not read or rotated.
- LIVE paid-guard rehearsal in PGlite: migrations 007, 008, and 009 kept the newest paid LIVE row, marked the older paid duplicate `duplicate_paid`, and parked the newer unpaid row as `superseded`. Migration 010 re-parks unpaid LIVE rows that an earlier 007/008 apply marked `expired` locally, so the next LIVE checkout can expire those Stripe sessions.

## Production backup/restore rehearsal

Authorization remains issue #542 comment `7941233951`: encrypted backup of `nova-operations-approval-rehearsal-db-583-qzr4` only after verifying the Windows worker `/32`, Docker PostgreSQL 16 clients, the exact private Google Drive folder, restricted access, capacity, and Sherita's separate key custody. Reported expiry remains Dec 23 2026 06:04 CT.

Read-only check on the approved Windows worker, with no dump, restore, upload, allowlist change, or secret printed:

- Docker 29.5.3 is available. `postgres:16` and `postgres:16-alpine` images are present. Host `psql`, `pg_dump`, and `pg_restore` are not on PATH.
- No `DATABASE_URL` or rehearsal connection secret is set on that worker or on this VM.
- Current worker public IPv4 was `73.65.127.152`. The rehearsal allowlist was not changed in this run.
- Drive search found private AMICOR folders, including `AMICOR` and `Amicor Business Vault`, and no rehearsal dump or folder identified as the approved backup vault. Dropbox search found no rehearsal dump.
- Encrypted files named `rehearsal.dump.enc` exist on the Windows machine under `nova-ops-approval-rehearsal-583`. Those filenames do not identify `nova-operations-approval-rehearsal-db-583-qzr4`, and the contents were not opened.
- Sherita's separate key custody was not confirmed. The Windows check found completion evidence still `prepared_not_sent`, and local key files remain on that machine. Key contents were not opened.
- Host `psql`/`pg_dump`/`pg_restore` are absent on the Windows worker; Docker `postgres:16` is present. The current worker IPv4 was `73.65.127.152`. The rehearsal allowlist was not changed.

No encrypted `pg_dump`, checksum, isolated restore, or source comparison was executed. Backup/restore remains blocked.

Read-only recheck on 2026-12-24 ~3:05 AM CT, Windows worker DESKTOP-T5MSVS1, with no dump, restore, upload, allowlist change, or secret printed:
- Render Postgres `dpg-dc22nojl550s73fuu3n0-a` is available, not suspended, plan `0.1c-256mb`, Virginia, Postgres 16, disk 1 GB, IP allowlist count 0. The live API has no `expiresAt`. Created 2026-11-23 6:04 AM CT. Updated 2026-12-23 12:07 PM CT.
- `DATABASE_URL` and rehearsal connection names are unset on the Windows worker and on this VM. The Render service `nova-operations-approval-rehearsal-583-qzr4` has env name `DATABASE_URL` present. The value was not read.
- Docker 29.5.3 and `postgres:16` / `postgres:16-alpine` images are present. Host `psql`, `pg_dump`, and `pg_restore` are absent. Current public IPv4 is `73.65.127.152`.
- Drive folder `Amicor Business Vault` exists, is unshared, and listed empty. A Dec 19 instruction named it as an owner-only store. Issue #542 comment `7941233951` required a private Drive folder and did not name it. Later notes still ask for owner confirmation. No `rehearsal.dump.enc` was found on Drive.
- Sherita key custody is not confirmed. Completion evidence `delivery_status` is `prepared_not_sent`. Local key files remain on the Windows machine. Contents were not opened.
- Two local files named `rehearsal.dump.enc` exist and were not opened. The filename does not identify `nova-operations-approval-rehearsal-db-583-qzr4`. Sibling evidence JSON does name that database.

Final owner-command recheck after 3:17 AM CT on 2026-12-24, still read-only:
- Database remains available, plan `0.1c-256mb`, allowlist count 0, `expiresAt` absent.
- No database connection-secret env name is present on the Windows worker.
- Public IPv4 remains `73.65.127.152`.
- Sherita custody remains `prepared_not_sent`.
- No new note confirms an approved backup destination.
- Backup and isolated restore were not started.

## Owner review checkpoint after `7e9fd7b1`

Owner comment `8026034671` kept PR #741 not accepted and asked for the four open Bugbot findings, regression tests, and a separate record of real TEST checkout gaps.

Code changes on this branch:
- A verified allowlisted Grok owner is bound to the password-mapped tenant. If the Grok `sub` tenant, the mapped tenant, or a simultaneous password session disagree, the request fails closed with `owner_tenant_mismatch`.
- Logout advances the sign-in generation. An in-flight checkout response that returns after logout does not redirect to Stripe and does not restore customer workspace state.
- A removed owner can be replaced only by a verified, allowlisted Grok identity. The replacement stays on the removed owner's tenant. A still-allowlisted different owner remains blocked.
- Auth rate limiting uses the proxy-observed hop, the right-most `X-Forwarded-For` address. A client-supplied left-most value does not open a new bucket. A malformed forwarded header, or an `X-Real-IP` that disagrees with that hop, returns `untrusted_forwarded_header`.
- Owner replacement runs in one transaction and migration `011` allows only one owner login. A replacement owner cannot open a second tenant before setup, and an empty stray tenant for that Grok `sub` is retired so the mapped workspace stays reachable.
- Customer checkout stays on the customer tenant even if that email is later allowlisted. Retired tenants are not rebound or scheduled. Migration `012` fails closed if more than one owner login exists.

## Real $49/$99 TEST reconciliation and fulfillment gaps

These gaps are separate from the auth fixes. FakeStripe results are not acceptance. No new checkout was created.

Owner comment `8027059756` (2026-12-24) records an independent read-only retrieve on Amicor Nova `acct_1URBfABCDlIbm4gm`, `livemode:false`:
- `$49` session `cs_test_a0yDLBDYMDK1kyzvjRWW2z9CT3bDEvrsOODC6F1tsY0hI1hkZXxl72kOJ6` is `complete` / `paid`, offer `growth_website_audit_49`, payment intent `pi_3UkqSmBCDlIbm4gm1UK6YBvR`.
- `$99` session `cs_test_a0PfiDw2Ko9mMiOxaMt10gywsmERTvNfQGxSndB2MxcQgR71KxgjyUa9VZ` is `complete` / `paid`, offer `growth_monthly_marketing_99`, subscription `sub_1UksEsBCDlIbm4gmMs8lfWqx`, invoice `in_1UksEsBCDlIbm4gmCkEQsaaS`.
- Both sessions carry metadata scope `pilot-org-36c940a75276c51c`, `stripe_live_authorized=false`, and `stripe_mode=TEST`.
- That evidence is Stripe-side payment status. It does not establish current subscription status or application fulfillment.

Cursor recheck on 2026-12-24 ~3:00 AM CT:
- The connected Stripe account remains Amicor Health ISF LLC sandbox `acct_1U5vQ1FhTT9JaEZu`, test mode. Amicor Nova is not connected.
- The owner Stripe retrieve was not repeated. Cursor still cannot read those sessions on the connected sandbox.
- This environment has no `STRIPE_SECRET_KEY` and no Growth database connection, so the isolated reconcile path was not run.
- `EXECUTED_TEST_CHECKOUT_VERIFIED` and tenant-scoped workspace fulfillment are not proven.
- Local Growth tests on this branch: 97/97 pass. Those tests use FakeStripe or fixture rows and are not acceptance for the recorded Amicor Nova payments.
- Published `nova-growth-pilot` still serves the previous bundle: `/api/auth/session` and `/api/customer/workspace` return 404. Unauthenticated reconcile returns 401 `missing_header`. Signed-out homepage still shows TEST mode.
- Health ISF `https://amicor-health-isf-py.onrender.com/api/enterprise/nova-growth/self-check` returned HTTP 200 at 3:00 AM CT: `connected`, `operations_linked`, and `bidirectional` true; ops report present; deploy SHA `b78a49cff5ed`; genuine prospects 8; automatic outreach false; Growth ops echo `stripe_live_authorized` true. Enterprise does not grant Growth Stripe LIVE.
- Sandbox $49 sessions that do exist are expired unpaid Creative Studio checkouts. The paid $79 session is supervised intake, not Growth.
- The published Growth host still runs the previous bundle, so customer reconcile and workspace fulfillment are not on that host.
- Local checkout without a TEST secret uses FakeStripe (`simulation_only: true`, `stripe_api_called: false`) and is excluded from acceptance.
- Service delivery on this app is the customer workspace fulfillment row after Stripe retrieve and reconcile. There is no separate audit-document delivery path. That path has not been verified with a real paid $49 or $99 TEST session on the Amicor Nova account.
- Rehearsal database `nova-operations-approval-rehearsal-db-583-qzr4` was available on the last read-only check, and backup remains mandatory. Allowlist, visibility, credentials, and publish were not changed.

## Remaining blockers

1. Release STOP: do not merge or publish until Saye and Sherita review and approve.
2. Live `nova-growth-pilot` still runs the previous public bundle until an authorized publish.
3. After publish, migrations `006` through `012` must apply on the Growth Postgres database.
4. Owner password setup still requires a verified Grok owner identity with a verified email matching the allowlist. Public registration of that email is reserved. The published host does not yet expose owner setup.
5. Application reconcile of the existing Amicor Nova TEST sessions still needs Cursor's Stripe connection on `acct_1URBfABCDlIbm4gm` in test mode, plus an isolated Growth database and the bound TEST secret. No new checkout was authorized.
6. Production rehearsal backup/restore is still blocked. The rehearsal database is available with an empty IP allowlist. No connection secret is available on the Windows worker or this VM, the approved Drive vault is not confirmed, and Sherita key custody is `prepared_not_sent`. Backup remains mandatory.
7. Live Growth ops echo currently reports `stripe_live_authorized: true`. This branch keeps LIVE checkout gated unless that flag is authorized. Automatic outreach remains off. No live charge was made in this run.

## Owner authentication verification

- Live published host `nova-growth-pilot` still runs the previous bundle: `GET /api/auth/session` and `POST /api/auth/owner-setup` return 404; unauthenticated dashboard and checkout return 401 `missing_header`. Homepage still shows TEST mode and `unauthorized`.
- Local rebuilt host with `CURSOR_APP_ID` set: unauthenticated owner-setup, dashboard, and checkout return 401 `missing_header`.
- Allowlisted public registration returns 403 `owner_email_reserved`.
- Owner setup rejects simulated identity, unverified email, and email mismatch. Verified allowlisted Grok identity is required before privileged registration.
- Customer sessions remain 403 `owner_workspace_required` on owner CRM APIs. After logout, the prior session cookie no longer authorizes dashboard access.
- A verified Grok owner identity was not available on this public-agent run, so privileged owner password setup was not completed against a real owner mailbox.

## Deployment procedure (do not execute while Release STOP is active)

1. Obtain written approval from Saye and Sherita.
2. Confirm production rehearsal backup/restore evidence, or record an explicit owner waiver. Do not publish on an expired or unbacked rehearsal database without that waiver.
3. Confirm exact-head CI on the approved commit, including the Growth test and build checks.
4. Keep `NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED` off and automatic outreach off. Do not rotate secrets.
5. Publish the approved Growth commit only.
6. Confirm build logs show migrations `006`, `007`, `008`, `009`, and `010` applied, or `migrate: up to date` after those files are present in `schema_migrations`.
7. Probe unauthenticated `/api/auth/session`, `/api/dashboard`, `/api/checkout`, and `/api/auth/owner-setup` and confirm fail-closed responses.
8. Register one customer test account on the published host and confirm owner CRM stays hidden.
9. Complete owner password setup only with a verified Grok owner identity whose email matches the allowlist.
10. Keep LIVE charges off until a separate owner authorization.
11. Record the published SHA, migration result, and probe results.

## Rollback procedure

1. Stop further publish attempts.
2. Republish the previously live Growth bundle. The current live host still serves that previous bundle until the first authorized publish. Do not drop `growth_login_accounts`, `growth_sessions`, or checkout tables.
3. Leave additive migrations in place. Application rollback does not reverse schema. `duplicate_paid`, `superseded`, and `credential_version` columns remain.
4. Confirm unauthenticated checkout remains 401 and the previous public purchase page is restored.
5. If a customer session was created on the new bundle, confirm logout and fail-closed dashboard access after rollback.
6. Do not enable LIVE charges or outreach during rollback.
7. Record the rolled-back SHA and the reason.
8. If the rehearsal database was allowlisted for backup, remove only the temporary `/32` and preserve preexisting rules.
