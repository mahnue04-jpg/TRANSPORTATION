# Nova Growth Agent — consolidated acceptance report

America/Chicago — 2026-12-13

## Scope

Branch `cursor/nova-growth-complete-8d4b` (from tip `cursor/nova-growth-customer-pilot-fd0b`).

Corrective completion for Enterprise S2S permanence, bidirectional ops reporting, unattended cron honesty, fictional-lead scrubbing in reports, $49/$99 commercial catalog gates, and mobile layout.

## Work completed (this session)

| # | Requirement | Result |
| --- | --- | --- |
| 1 | Permanent Enterprise auth | App Secrets rebound for pilot; `token_reentry_required: false`; `/api/enterprise/auth-status`; S2S normalize+fingerprint module |
| 2 | Bidirectional Central/Enterprise | Health ISF `POST /api/enterprise/nova-growth/report` + dashboard `bidirectional` when ops report present; cron `pushOps: true`; optional `NOVA_CENTRAL_API_BASE` |
| 3 | Unattended schedules/webhooks | Public machine paths unchanged; cron pushes Enterprise ops; secrets bound (`CRON_SECRET`, Stripe webhook secrets) |
| 4 | Genuine buyer discovery | Allowlist/qualify path preserved; reports subtract fictional/demo from genuine counts |
| 5 | Owner-approved outreach | Existing prepare/approve/deliver; auto outreach remains refused |
| 6 | Appointments / follow-ups | Existing book + queue-only follow-ups; cron does not auto-send |
| 7 | $49 / $99 + Stripe | Catalog prices 4900/9900; LIVE still fail-closed unless owner flag |
| 8 | No fictional/misleading claims | Ops payload honesty fields; fictional demoted in counts |
| 9 | Desktop/mobile | Mobile CSS: full-width panels, touch CTAs, horizontal tables |
| 10 | Tests | Pilot `npm test` (run in CI/local this session) |
| 11 | Deploy | Pilot republish via Cursor publish-app; Health ISF needs Manual Deploy of this tip for `/report` (live currently 404) |
| 12 | This report | `evidence/nova-growth/GROWTH_AGENT_ACCEPTANCE_REPORT.md` |

## Production verification (observed)

| Check | Result | Notes |
| --- | --- | --- |
| Health ISF auth-metadata | **PASS** | `configured:true`, fingerprint `82cf91ee4bcb`, len 152 |
| Health ISF `/report` | **FAIL (pre-deploy)** | HTTP 404 until this tip is deployed to `amicor-health-isf-py` |
| Pilot public cron without secret | **BLOCKED by host shell** | Returns Cursor HTML gate HTML (200) — verify after republish that `public_paths` reach handlers |
| Stripe LIVE | **OFF** | `stripe_live_authorized:false` echoed by auth-metadata |
| Automatic outreach | **OFF** | Fail-closed |

**Do not declare Growth production-complete until:** (1) Health ISF Manual Deploy includes `/report`, (2) pilot cron returns JSON with valid `CRON_SECRET`, (3) authenticated dashboard shows `fingerprint_match:true` and `bidirectional:true` after one ops push.

## App Secrets (bound, no values)

Pilot uses: `CRON_SECRET`, `NOVA_ENTERPRISE_API_BASE`, `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN`, outreach SendGrid/from/allowlist, Stripe TEST + LIVE keys/webhook secrets + LIVE authorize flag (LIVE stays off unless secret value is true).

Manage at https://cursor.com/dashboard/apps/security/secrets — never paste into chat.

## Spending

**$0** — no new infrastructure, no LIVE charges, no paid ads.

## Honest readiness

| Metric | Estimate |
| --- | --- |
| Growth commercial readiness | ~70% code / **blocked** on Health ISF `/report` deploy + live cron JSON proof |
| Autonomous operation | ~55% (schedules exist; host gate + report 404 block proof) |
| Bidirectional Enterprise | Code complete; **production incomplete** until report route live |
