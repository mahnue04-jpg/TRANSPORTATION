# Nova Growth Enterprise Auth Fix — Acceptance Report

America/Chicago — 2026-12-13

## Failure confirmed (pre-fix)

| Check | Result |
| --- | --- |
| Growth deploy | `acd03336d7ac` |
| Live app | `https://nova-growth-pilot.apps.grok.bot` |
| Health ISF `/api/health/live` | HTTP 200 |
| Health ISF auth-metadata | `configured:true`, `expected_len:152`, `expected_token_fingerprint:82cf91ee4bcb`, org `AMICOR-DEFAULT` |
| Growth → dashboard | HTTP 401 after preflight 200 |
| Lengths | Growth provided **154** vs ISF expected **152** |
| Fingerprints | Mismatch |

## Root cause

`NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN` resolved at Growth runtime to a **154-character** value while Render Health ISF expects the authorized **152-character** secret (fingerprint `82cf91ee4bcb`). Delta of +2 is consistent with wrapping quotation marks / conflicting env injection artifacts. App Secrets for the Growth pilot were rebound; normalize on Growth previously did not fingerprint-align across env conflicts and unpaired/escaped quote variants.

## Corrections applied

1. **Trace** — Growth reads `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN` then fallback `NOVA_ENTERPRISE_SERVICE_TOKEN`; headers `X-Amicor-Nova-Growth-Service-Token` + opaque Bearer; probe uses auth-metadata then dashboard.
2. **Normalize (Growth)** — `sanitizeServiceTokenHeader` now also strips unpaired quotes and JSON-escaped wrapping quotes; new `resolveAlignedServiceToken` tries primary+alt env candidates and prefers the variant whose fingerprint matches Health ISF auth-metadata.
3. **Normalize (Health ISF code)** — `growth_enterprise_s2s.normalize_service_token` mirrors unpaired/escaped quote stripping (Render Manual Deploy still required for ISF runtime to pick this up; Growth can align to current Render fingerprint without waiting).
4. **Rebind** — Growth pilot App Secrets rebound (no values in chat): enterprise token + API base, cron, outreach, Stripe TEST/LIVE keys/webhooks/flags, owner allowlist.
5. **Tests** — Pilot unit tests cover 154→152 quote wrap and alt-env fingerprint preference.

## Verification targets (post-publish)

| Check | Target |
| --- | --- |
| New deploy SHA | `871953a09b77` (live after merge to `main`) |
| `fingerprint_match` | `true` |
| `service_token_provided_len` | `152` |
| Dashboard probe | HTTP 200 |
| Ops report push | HTTP 200 using genuine DB counts |
| `operations_linked` / `bidirectional` | `true` after genuine report |
| Stripe LIVE / auto outreach | remain **false** |

## Post-publish results — 2026-12-13 23:10 UTC

| Check | Result |
| --- | --- |
| Branch / tip | `cursor/nova-growth-enterprise-auth-fix-deef` @ `1007bb95`, pushed |
| Deploy marker in `lib/deploy-meta.js` | `871953a09b77` (fix commit) |
| App Secrets binding | All Growth names already bound (personal): enterprise token, `NOVA_ENTERPRISE_API_BASE`, `CRON_SECRET`, outreach, Stripe TEST/LIVE, owner allowlist. No rebind or value change |
| `npm run build` | Pass (`migrate: nothing to do`) |
| `npm test` | 72/72 pass |
| Local dev `127.0.0.1:4310/api/version` | HTTP 200, `deploy_sha_short: 871953a09b77`, Stripe `fake`, LIVE/outreach `false` |
| `publish-app` (`nova-growth-pilot`) | **Preview only**: `previewOnly: not_on_default_branch`, preview built. The live app updates only from `main`; Auto-Publish is on, so **merging this branch into `main` publishes it** |
| Health ISF `/api/health/live` | HTTP 200 |
| Health ISF auth-metadata | `configured:true`, `expected_len:152`, `expected_token_fingerprint:82cf91ee4bcb`, `normalize_status:ok`, `token_source_kind:environment`, org `AMICOR-DEFAULT` resolved |
| Health ISF `growth_ops_echo.ops_report_present` | `false` (no genuine ops report received yet) |
| Live Growth `fingerprint_match` / `provided_len` / connected / probe / `operations_linked` / `bidirectional` | **Not verified**. The app is private, so this VM gets only the Cursor sign-in page, and live still runs the pre-fix build until merge |
| Stripe LIVE / automatic outreach | Remain `false` (Health ISF echo and local `/api/version`) |

### Remaining owner steps

1. Merge the auth-fix PR into `main`. Auto-Publish then updates `https://nova-growth-pilot.apps.grok.bot`.
2. Signed in, open the app's Enterprise status and confirm `fingerprint_match:true`, `service_token_provided_len:152`, dashboard probe HTTP 200, then `operations_linked` / `bidirectional` `true` after the next genuine ops report.
3. If it still reports `fingerprint_match:false` after merge, follow the owner note below.

## Post-merge results — 2026-12-13 23:07 UTC

| Check | Result |
| --- | --- |
| PR | [#677](https://github.com/mahnue04-jpg/TRANSPORTATION/pull/677) merged 2026-12-13T23:05:59Z |
| Merge SHA on `main` | `99934ad5316595338600673683eca0cae65f5a67` |
| `main` deploy marker | `871953a09b77` |
| Auto-Publish to `nova-growth-pilot` | **Confirmed live** (Grok Build publish notice, 2026-12-13 ~23:07 UTC): `https://nova-growth-pilot.apps.grok.bot` published from `main` commit `99934ad53165`, deploy marker `871953a09b77`, replacing the previous version in place. Visibility stays private (owner-only). The app uses the bound App Secrets, not sample data |
| Publish security review | One low-severity note, **non-blocking**: `cursor-app.json` exposes `/api/schedules/cron`, `/api/schedules/enterprise-sync` and `/api/checkout/webhook` without Cursor sign-in so machine callers can reach them. Cron and enterprise-sync still require `CRON_SECRET` / `NOVA_GROWTH_CRON_SECRET`. The checkout webhook still requires a Stripe signature. **Unchanged** in this fix |
| Health ISF auth-metadata (re-probed) | `configured:true`, `expected_len:152`, `expected_token_fingerprint:82cf91ee4bcb`, `normalize_status:ok`, org `AMICOR-DEFAULT`. **Pass** |
| Health ISF `growth_ops_echo` | `ops_report_present:false`, LIVE/outreach `false` |
| Growth `fingerprint_match` / `service_token_provided_len` / dashboard probe / `operations_linked` / `bidirectional` | **Pending owner check**. Needs a signed-in Cursor session (or the cron secret, which the agent VM does not hold). From the agent VM, every route on the private app returns the Cursor sign-in page |

### Owner acceptance steps (signed in)

1. Open `https://nova-growth-pilot.apps.grok.bot/api/version` and confirm `deploy_sha_short: 871953a09b77`.
2. Open the Enterprise status in the app and confirm `fingerprint_match:true`, `service_token_provided_len:152`, dashboard probe HTTP 200.
3. After the next genuine ops report, confirm `operations_linked` / `bidirectional` `true` and Health ISF `growth_ops_echo.ops_report_present:true`.

## Owner note (only if fingerprint still mismatches after publish)

Update the **value** of `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN` at [Apps → App Secrets](https://cursor.com/dashboard/apps/security/secrets) so it matches Render `amicor-health-isf-py` fingerprint `82cf91ee4bcb` (len 152). Do not paste into chat. Do not rotate Render.

## Spending

**$0** — no new infrastructure, no LIVE charges, no credential rotation.

## Live mismatch follow-up — 2026-12-13 ~23:22 UTC

Owner console still reported `provided_len:154` / fingerprint `f8f436d15dce` vs expected `82cf91ee4bcb` after quote normalize shipped. Quote stripping alone was insufficient for residual wrappers (brackets/braces/parens/backticks/JSON-string encoding). Growth `resolveAlignedServiceToken` now peels small edge artifacts when auth-metadata `expected_len` is known and prefers the fingerprint match. No Render rotate; App Secret value edit only if peel still cannot match.

## Binding scope / deployment investigation — 2026-12-13 23:55 UTC (5:55 PM CT)

Only normalized lengths, fingerprints, binding sources and deployment identifiers are recorded. No secret values were read: the agent VM holds no Growth, Enterprise or Render credentials.

### Deployment identifiers

| Component | Identifier | Source |
| --- | --- | --- |
| Growth live (`nova-growth-pilot`, private) | commit `1886e2bd4035`, deploy marker `06336d59de4d` (edge peel included) | Grok Build publish-live notice ~23:29 UTC |
| Health ISF Render (`amicor-health-isf-py`) | `deploy_commit 614dd83b632d` (PR #676 merge), `deploy_branch fix/creative-studio-restore-page-20261031` | public `/api/health/live` |
| PR #676 | merged into `fix/creative-studio-restore-page-20261031` (the Render deploy branch) | GitHub |
| PR #677 (`99934ad5`) and the edge-peel commit `06336d59` | merged into `main`, **not** on the Render deploy branch | `git merge-base` |

Health ISF at `614dd83b` normalizes only BOM, zero-width characters, NBSP, CR/LF and wrapping quotes, then requires an exact length plus an HMAC match. The ISF-side normalize additions in #677 and `06336d59` are not deployed. **That is not the cause**: Growth tries a superset of those normalizations, plus the edge peel, against ISF's published fingerprint. If any variant matched, Growth would send the exact 152-character token, which `614dd83b` accepts. A Render redeploy is not required for auth.

### Token binding scope and precedence

| Name | Growth app binding | Runtime precedence in Growth | Health ISF |
| --- | --- | --- | --- |
| `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN` | Bound, personal secret, single owner (no team duplicate, so no ambiguity) | Primary candidate | Primary env; `env_key_present:true`, `token_source_kind:environment`, normalized **len 152 / fp `82cf91ee4bcb`** |
| `NOVA_ENTERPRISE_SERVICE_TOKEN` | **Not bound**; no App Secret of this name exists for the user | Fallback candidate, used only if set; it is tried and fingerprint-checked as well | Secondary env name (only read if the primary is absent) |

There is no conflicting Growth binding: only one token name reaches the app. A stale host variable under the fallback name could not cause the mismatch either, because Growth would fingerprint-check it and use it only if it matched.

### Health ISF self-check (public, ISF uses its own Render token)

`GET /api/enterprise/nova-growth/self-check` returned **HTTP 200**, `ok:true`, `nova_growth.connected:true`, org `AMICOR-DEFAULT`, `operations_linked:false`, `bidirectional:false`, `ops_report_present:false`, `deploy_sha_short:null`. Health ISF's own auth path is healthy. **Health ISF has never received a Growth ops report**, so no authenticated Growth request has ever succeeded. The Health ISF unattended tick was deliberately not triggered: it would store an ISF-generated snapshot, not an authentic Growth report.

### Findings

1. **Incorrect secret value (most likely root cause).** The owner's `154 / f8f436d15dce` reading came from the `nova-enterprise-auth` console, which reads the same personal App Secret. Both apps report the same normalized value, so the divergence lives in the personal App Secret value itself, not in per-app injection, precedence or Render deployment. The edge peel covers any two extra characters at either end; if the live Growth panel (`1886e2bd`) still shows `service_token_provided_len:154` with a `service_token_resolve_label` that does not end in `:edge_L_R`, the stored value differs from Render beyond its edges (or is a different token), and only a value correction fixes it.
2. **Edge peel in production: deployed, runtime outcome unobserved.** The live build is `1886e2bd` per the publish notice. The app is private, so the agent VM sees only the Cursor sign-in page, and the panel's `service_token_resolve_label`, `fingerprint_match` and `probe_status` require the signed-in owner.
3. **Authentic scheduled ops report is blocked by Private visibility.** Growth's `*/15` `/api/schedules/cron` pushes ops reports after re-aligning the token, but every unauthenticated request to a private app gets the Cursor sign-in page (see `FINAL_PRODUCTION_ACCEPTANCE.md`). Scheduled delivery needs the owner to set the app to Public (the machine routes stay guarded by `CRON_SECRET` / Stripe signature), **and** a correct token value.

### Acceptance (required: all pass)

| Criterion | Status |
| --- | --- |
| Health ISF auth-metadata len 152 / fp `82cf91ee4bcb` | PASS |
| Health ISF self-check HTTP 200 (ISF's own token) | PASS |
| Growth → ISF dashboard HTTP 200 | **NOT MET**: no evidence of a successful Growth request; last owner reading was a 154 / `f8f436d15dce` mismatch |
| `fingerprint_match:true` | **NOT MET** |
| `operations_linked:true` | **FAIL** (ISF self-check `false`) |
| `bidirectional:true` | **FAIL** (ISF self-check `false`) |
| Authentic scheduled ops report | **FAIL** (`ops_report_present:false`; cron blocked by Private visibility) |
| No credential exposure / rotation / outreach / billing change / spend | PASS |

### Owner actions (agent cannot perform: the tools bind names only and cannot set values or visibility)

1. Signed in, open the Growth Enterprise status on `1886e2bd` and note `service_token_resolve_label`, `service_token_raw_len`, `service_token_provided_len`, `fingerprint_match`, `probe_status`.
2. If not matched: at [Apps → App Secrets](https://cursor.com/dashboard/apps/security/secrets), edit the **value** of the personal `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN` to the exact Render `amicor-health-isf-py` value (len 152, fp `82cf91ee4bcb`), then press **Apply**. Do not rotate Render, and do not paste the value into chat. This also fixes `nova-enterprise-auth`, which shares the secret.
3. For an authentic scheduled ops report, set `nova-growth-pilot` to **Public** in Publish Settings (or accept owner-triggered reports from the signed-in dashboard instead), then confirm Health ISF `growth_ops_echo.ops_report_present:true` with `deploy_sha_short:06336d59de4d`, and self-check `operations_linked` / `bidirectional` `true`.

