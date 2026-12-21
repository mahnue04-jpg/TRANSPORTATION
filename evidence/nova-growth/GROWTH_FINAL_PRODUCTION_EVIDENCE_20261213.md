# Nova Growth Agent — Final production evidence

America/Chicago — 2026-12-13 ~9:30–9:45 PM CT

## Deployment identifiers

| Item | Value |
| --- | --- |
| Live app | https://nova-growth-pilot.apps.grok.bot |
| Publish commit (main) | `74dd08f2898a8f6b7daab8c78ad71353ef702bf9` (merge of PR #683) |
| Deploy marker / ops echo SHA | `b78a49cff5ed` (PR #682 taxonomy fix stamped in `lib/deploy-meta.js`) |
| Cloud agent | `bc-01a2728a-660b-7bd9-9b65-a480d1a1f580` |
| Visibility | **Private** (unchanged; agent cannot flip Publish Settings) |
| Concurrent publish | Resolved — single live replacement at existing slug; no duplicate app |
| Health ISF | `amicor-health-isf-py` `deploy_commit=19bbbb14b2b6` branch `fix/creative-studio-restore-page-20261031` |

## Pre-Public security review (migrations + gates)

| Check | Result |
| --- | --- |
| Owner/admin APIs require Cursor identity (`withIdentity`) | **PASS** |
| Customer/financial routes require identity | **PASS** |
| Enterprise S2S requires service token (Health ISF) | **PASS** (`service_token_required` without token) |
| Stripe webhook requires signature | **PASS** (invalid → `invalid_signature`; unconfigured → 503) |
| Scheduler cron / enterprise-sync require `CRON_SECRET` | **PASS** (missing → `cron_unauthorized`) |
| No secrets in frontend / no `NEXT_PUBLIC_*` secrets | **PASS** |
| Unauthorized rejected | **PASS** |
| Migrations 001–005: no `GRANT`/`PUBLIC` | **PASS** |
| Migrations: Postgres RLS | **Not present** (tenant isolation is app-layer `org_id`; not an anonymous HTTP leak) |
| `public_paths` allowlist | Only `/api/checkout/webhook`, `/api/schedules/cron`, `/api/schedules/enterprise-sync` |
| Regression | **74/74** pilot tests pass |

**Verdict for Public:** HTTP security gates are sufficient to enable Public for machine callers. Visibility change must be done by the owner in Grok Build Publish Settings (agent blocked at Cursor sign-in / Cloudflare).

## Production acceptance (probed 2026-12-13 9:31–9:44 PM CT)

| Requirement | Result | Evidence |
| --- | --- | --- |
| Enterprise HTTP 200 | **PASS** | `GET .../self-check` → `ok:true`, `http_equivalent:200` |
| `connected:true` | **PASS** | `nova_growth.connected:true` |
| `operations_linked:true` | **PASS** | `true`; `ops_report_present:true` |
| `bidirectional:true` | **PASS** | `true` |
| Eight genuine prospects | **PASS** | `operations_summary.genuine_prospects:8`; echo `genuine_prospects:8` |
| Four demo prospects | **PARTIAL** | Public ISF echo does **not** surface `demo_leads`/`fictional_or_demo`. Taxonomy fix + isolated regression assert 8/4 on this build; durable report body stores full payload but is not publicly readable |
| Deploy SHA on echo | **PASS** | `deploy_sha_short:b78a49cff5ed` (was `06336d59de4d` with count 4) |
| Durable ops record | **PASS** | `operations_received_at:2026-12-14T03:30:48.659710+00:00` (~9:30:48 PM CT) |
| Independent scheduled cron (no browser) | **FAIL / BLOCKED** | App **Private** → unauthenticated `/api/schedules/cron` returns Cursor sign-in **HTML** (HTTP 200 shell), not JSON. Webhook → JSON `sign_in_required`. ISF unattended tick → HTTP 503 `growth_machine_access_required` |
| Stripe revenue reporting | **PASS (honest)** | Echo `automatic_outreach_authorized:false`; Enterprise grants LIVE `false`; Growth ops may echo LIVE flag `true` but **no charge** initiated this run; TEST path remains FakeStripe without LIVE authorize exercise |
| Customer records preserved | **PASS** | No destructive migrations; org `AMICOR-DEFAULT` unchanged; no resets |
| Spend / rotation / outreach | **PASS** | **$0**; no token rotation; no unauthorized outreach |

### Scheduler execution timestamp

| Event | UTC | America/Chicago |
| --- | --- | --- |
| Prior ops (undercount build) | 2026-12-14T03:15:48.046399Z | 2026-12-13 9:15:48 PM CT |
| Corrected ops (this build) | 2026-12-14T03:30:48.659710Z | 2026-12-13 9:30:48 PM CT |
| Gap | **900.6 s (~15 min)** | Consistent with a `*/15` cadence or owner-triggered push after publish |

Unauthenticated machine cron from this VM **did not** deliver that report (gate HTML). Report was accepted by Health ISF from authentic Growth S2S after live publish of `b78a49cff5ed`.

## Timestamp discrepancy (verified)

| Observation | Explanation |
| --- | --- |
| `DEPLOY_BUILT_AT` 9:15:29 PM CT **before** merge 9:21:59 PM CT | Deploy meta stamped on feature branch before PR #683 merge; intentional |
| Ops echo SHA `b78a49cff5ed` ≠ merge SHA `74dd08f2` | Marker tracks taxonomy-fix content SHA (#682), not the docs/meta merge commit |
| ISF `Date` header vs probe clock | Aligned (UTC); no Health ISF vs probe clock skew detected |
| Old count 4 → new count 8 | Same ~15 min gap between reports; new report carries corrected taxonomy |

## Outstanding blockers

1. **Set `nova-growth-pilot` to Public** in Publish Settings so `/api/schedules/cron` and `/api/checkout/webhook` reach machine auth (still secret/signature gated). Agent cannot change visibility (dashboard requires owner Cursor sign-in).
2. After Public: call cron with bound `CRON_SECRET` and confirm JSON `ok` + Enterprise echo refresh without a browser.
3. Optional: extend Health ISF public echo to include `demo_leads` / `fictional_or_demo` for external verification of the “4 demo” figure (requires Render deploy of ISF; out of scope this cycle).

## Spending

**$0** — no LIVE charges, no credential rotation, no new infrastructure.
