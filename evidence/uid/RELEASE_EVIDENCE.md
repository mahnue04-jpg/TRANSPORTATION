# Unified Intelligence Dashboard — Dec 10 package evidence

## Commit / PR
- Branch: `cursor/unified-intelligence-dashboard-8d4b`
- Head: `2e213d37746a30f89f1407aca5066800e751216f`
- PR: https://github.com/mahnue04-jpg/TRANSPORTATION/pull/639
- Base: `feature/nova-commerce-growth-foundation-20261203` (#606) including #608 session guards

## Design lock
- Owner comment: https://github.com/mahnue04-jpg/TRANSPORTATION/issues/607#issuecomment-7578391083
- Layout preserved: dark navy command center, sidebar IA, six KPI cards (honest unavailable), funnel, module grid, activity/scheduler, revenue pipeline, global discovery

## Tests run locally
- `node --test backend/static/nova-workspace/central-owner-activity.test.cjs` → 50/50 pass
- Isolated pytest (owner ops + catalog + stripe snapshot) → 11/11 pass

## Product connection evidence (API contracts; live probes default off)
| Product | Commercial availability | Connection health default |
|---|---|---|
| VoiceLedger Personal | free preview · $39 listed · sales disabled | CHECK_DISABLED until owner refresh |
| VoiceLedger Business | free preview · $39 listed · sales disabled | CHECK_DISABLED until owner refresh |
| Operations Agent | paid plans available | CHECK_DISABLED until owner refresh |
| Growth / Work & Revenue / Creative / CFSS / remaining catalog | per `central_product_catalog.py` | UNKNOWN / NOT_APPLICABLE / CHECK_DISABLED — never fabricated REACHABLE |

## Stripe
- Adapter: `central_stripe_snapshot.py` + route `GET /api/nova/work/central-stripe-snapshot`
- TEST/live separated; unknown ≠ zero; verified revenue remains null without settlement proof
- No payment writes; live read requires explicit env allow

## Owner ops
- Durable SQLite comments/threads, assignments, audit, scheduler pause/resume recording only
- `dispatch_authorized: false` always

## Exact-head CI (commit `2e213d3`)
- `uid-package` — success
- `owner-activity` — success
- `qualification-regression` — success
- `Cloudflare Pages` — success
- `Cursor Bugbot` — neutral / skipped
- Prior package commit `384c4e94` — all 8 checks success
- `backend-diagnostic` — still in progress at evidence update; subscription watching for terminal result

## Deployment URL
- This PR does **not** deploy production.
- Cloudflare Pages preview (commit `2e213d3`): https://068dc6d3.amicor-public.pages.dev
- Branch preview: https://cursor-unified-intelligence.amicor-public.pages.dev
- Existing isolated staging baseline (unchanged by this PR): Render dep `dep-dc31sggn74is73e4bvi0` on private repo `nova-central-intelligence-staging` branch `feature/central-commercial-center-20261124`.
- Hosted Nova workspace / API activation of this package still requires separate owner authorization on an existing staging service.

## Screenshots
- `uid-desktop-acceptance.png` — dark navy UID with sidebar + KPIs + funnel
- `uid-mobile-acceptance.png` — responsive command-center nav wrapping
- `uid-desktop-full-acceptance.png` — taller viewport capture

## Staging reconcile (owner-authorized private Render target)
- Staging repo: `mahnue04-jpg/nova-central-intelligence-staging` branch `feature/central-commercial-center-20261124`
- Staging tip ready to pin: `18d6b7ad2e55197efc5bb4bd81658208e8e848b0`
- Upstream package pin inside staging `build.sh`: `76840fa65585d7dbd7ad3a83410cbd553bcd76f2`
- Overlay serves authenticated `/nova/workspace` UID + owner-ops/catalog/Stripe routes
- Local staging replica verified: 20-product directory, Stripe verified revenue null, owner comments/assignments, scheduler pause with `dispatch_authorized: false`
- Staging screenshots: `evidence/uid/uid-staging-desktop.png`, `evidence/uid/uid-staging-mobile.png`
- Render service `srv-dbuvlccipgvc73d316ug` still on rollback baseline `dep-dc31sggn74is73e4bvi0` / `a5090d16…` until Manual Deploy or `RENDER_API_KEY` is available (auto-deploy disabled)

## Hosted follow-up package (comment 7589566280)
- Commits: compact UID layout + owner-ops durability/heartbeat/VoiceLedger evidence on `cursor/unified-intelligence-dashboard-8d4b`
- Hosted baseline already live: Render `dep-dcdbd7t6e07s73f0pt1g` at staging `18d6b7a` (https://nova-central-intelligence-staging.onrender.com/)
- VoiceLedger checkout evidence defaults to non-verified (offline ledger; sales remain disabled unless `NOVA_VOICELEDGER_CHECKOUT_EVIDENCE=verified`)
- Owner ops reports `storage_durability` (ephemeral vs persistent); free Render disk is ephemeral unless `/var/data` or `NOVA_CENTRAL_OWNER_OPS_PERSISTENT=true`
- Scheduler heartbeat + pause/resume recording only; `dispatch_authorized` always false

## Remaining blockers
1. Staging env flags + allowlisted owner org/email/user_id + SQLite path must be set before APIs return data.
2. Stripe restricted TEST key + optional charge/sub/customer id lists required for non-unconfigured snapshots.
3. Product health probes remain off unless `NOVA_CENTRAL_PRODUCT_HEALTH_CHECKS=true`.
4. Production / Growth launch deployment not authorized by this package.
5. ChatGPT master visual URL was not fetchable (403); acceptance compared against owner design-lock text + captured local screenshots.

## Rollback
Disable `NOVA_CENTRAL_OWNER_OPS_ENABLED` / related flags; revert PR #639. No production schema migrations.

## Auth repair follow-up (2026-12-10)
- Root cause: staging-sign-in.js disabled submit with empty status and no timeout.
- Package repair branch `cursor/uid-auth-repair-fd0b` extends #641 with cache bust + staging-owner-sign-in module.
- Staging overlay must copy package sign-in over overlay JS and Manual Deploy existing Render service.
