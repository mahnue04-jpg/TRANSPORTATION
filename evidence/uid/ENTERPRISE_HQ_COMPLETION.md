# AMICOR Central Intelligence Enterprise — Headquarters completion

Date: 2026-12-11 (America/Chicago)

## Package

- Branch: `cursor/nova-central-enterprise-hq-03f6`
- Base: `cursor/uid-enterprise-backend-8d4b` @ `9b9278e6` (PR #639 package tip)
- Related open PRs reviewed: #639, #640, #642, #644, #608, #623

## Staging baseline reviewed

- URL: https://nova-central-intelligence-staging.onrender.com/
- Render service: `srv-dbuvlccipgvc73d316ug`
- Hosted health: `{"status":"ok","environment":"staging","synthetic_only":true}`
- Owner note: deployed commit `da19376…` is on the private staging overlay repo, not TRANSPORTATION history

## What this package completes

1. **Central executive engine** — `central_executive_engine.py` converts the owner objective into operational plans, prioritized assignments, deadlines, dependencies, approval requirements, monitoring and failure-recovery policy.
2. **Persistent business objective** — “Acquire at least one paying customer before December 31, 2026.” Survives restart via owner-ops SQLite/Postgres (`business_objectives`).
3. **Two simultaneous divisions** — Revenue & Customer Acquisition + Product Development & Engineering. Development never replaces revenue ops.
4. **Durable assignment system** — Unique id, responsible agent, objective, scope, priority, deadline, authorization, spending limit, status, progress, evidence, failure reason, retry policy, acknowledgment.
5. **Controlled dispatch** — `central_assignment_dispatch.py` connects supported worker interfaces only when `NOVA_CENTRAL_DISPATCH_ENABLED=true`. Creating an assignment is never execution. Cursor control is never claimed.
6. **Customer acquisition engine** — 15-stage pipeline with honest empty/unknown states.
7. **Marketing command** — Channel inventory + proposals; paid ads stay `blocked_unapproved_spend` without owner approval.
8. **24/7 ops cycle** — `central_ops_cycle.py` hooked into existing Commerce Growth scheduler host; no new cron/database.
9. **Owner command center UI** — Preserved UID design; added headquarters, divisions, acquisition, marketing and agent registry sections.

## Test results

- Isolated Python Central package: **27/27 pass**
- Node UID suite: **53/53 pass**

## Safety preserved

- No Stripe LIVE / real-money keys
- No uncontrolled mass outreach
- No fabricated buyers, contracts, payments or customers
- No new scheduler or database
- Delivery / Nova Core freezes respected (Enterprise HQ extension only; no Delivery feature work)
- Production customer DSNs refused

## Hosted activation still required (owner)

1. Merge/pin this package into staging overlay after review
2. Set staging env: owner allowlists, Postgres confirmed/verified, `NOVA_CENTRAL_OPS_CYCLE_ENABLED`, optional `NOVA_CENTRAL_DISPATCH_ENABLED`
3. Keep Work & Revenue cron `crn-dca5uqek1f9s738t13p0` and staging DB `dpg-dca5ubuk1f9s738svo2g-a` — do not replace
4. Authorize any paid marketing spend separately (`NOVA_CENTRAL_PAID_ADS_ACTIVATION`)

## GO / NO-GO

- **Implementation GO** for Enterprise headquarters coordination package
- **Customer-acquisition GO for continued qualified pipeline work**
- **Paying-customer outcome NO-GO until** a genuine buyer accepts and payment verifies (currently unknown / none fabricated)
