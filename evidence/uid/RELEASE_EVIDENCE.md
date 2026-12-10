# Unified Intelligence Dashboard — Dec 10 package evidence

## Commit / PR
- Branch: `cursor/unified-intelligence-dashboard-8d4b`
- Head: see `git rev-parse HEAD`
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

## Deployment URL
- This PR does **not** deploy production.
- Existing isolated staging baseline (unchanged by this PR): Render dep `dep-dc31sggn74is73e4bvi0` on private repo `nova-central-intelligence-staging` branch `feature/central-commercial-center-20261124`.
- Hosted activation of this package requires separate owner authorization on an existing staging service.

## Screenshots
- `uid-desktop-acceptance.png` — dark navy UID with sidebar + KPIs + funnel
- `uid-mobile-acceptance.png` — responsive command-center nav wrapping
- `uid-desktop-full-acceptance.png` — taller viewport capture

## Remaining blockers
1. Staging env flags + allowlisted owner org/email/user_id + SQLite path must be set before APIs return data.
2. Stripe restricted TEST key + optional charge/sub/customer id lists required for non-unconfigured snapshots.
3. Product health probes remain off unless `NOVA_CENTRAL_PRODUCT_HEALTH_CHECKS=true`.
4. Production / Growth launch deployment not authorized by this package.
5. ChatGPT master visual URL was not fetchable (403); acceptance compared against owner design-lock text + captured local screenshots.

## Rollback
Disable `NOVA_CENTRAL_OWNER_OPS_ENABLED` / related flags; revert PR #639. No production schema migrations.
