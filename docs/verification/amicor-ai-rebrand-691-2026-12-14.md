# AMICOR AI rebrand — Issue #691 completion report

**Date:** 2026-12-14 (America/Chicago)  
**Legal entity:** AMICOR HEALTH ISF LLC  
**Official website:** https://getamicor.com  
**Branch:** `cursor/amicor-ai-rebrand-6805`  
**Directive:** Owner-authorized customer-facing Nova → AMICOR / AMICOR AI display rebrand.

## Scope executed

Customer-facing display labels updated across:

- Public website (`website/**`) product chrome, titles, nav, CTAs, early-access options, lead allowlists
- Website generators (`website/_generate.py`, `website/_refresh.py`) so CI regeneration cannot reintroduce Nova chrome
- Product UI shells (`backend/static/nova-*`, marketing pages, branding maps)
- Assistant identity (`brand.js` `assistantName`, prompts, conversational greetings)
- Stripe **product display names** only (`FOUNDING_PRODUCT_NAME`, `STANDARD_PRODUCT_NAME`, operations billing labels)
- Email/notification default subject/copy where Nova appeared as a product label
- Creative Studio spoken SSML aliases (`AMICOR AI` → `AH-mih-kor AI`) and customer-facing generation/provider copy
- Display-asserting unit tests aligned to new labels

Tooling: `scripts/rebrand_nova_display_names.py` (guarded phrase rewrite with path/ID protection).

## Explicitly preserved

- `/api/nova/**` and `/nova/**` routes and website folder URLs (`/ask-nova/`, `/nova-growth/`, …)
- Stripe lookup keys (`nova_saas_founding_monthly`, `nova_saas_standard_monthly`), price amounts, webhook routes
- `PRODUCT_METADATA["nova_product"]`, env vars (`NOVA_*`, `STRIPE_NOVA_*`)
- Database tables/migrations and Python package paths `app.core.nova.*`
- Legacy lead product aliases (`Ask Nova`, `Nova Operations Agent`, …) accepted for in-flight forms and historical links
- No token rotation, no new infrastructure, no live charges, no destructive DB changes

## Approved product display names applied

| Display name |
|---|
| AMICOR AI |
| Ask AMICOR |
| AMICOR Growth Agent |
| AMICOR Operations Agent |
| AMICOR Creative Studio |
| AMICOR Work & Revenue |
| AMICOR Enterprise |
| AMICOR Central Intelligence |
| AMICOR Casting & Auditions |
| AMICOR Snap |
| AMICOR Today |
| AMICOR Workspace |
| AMICOR Business |
| AMICOR Freight |

## Regression results (this cycle)

| Suite | Result |
|---|---|
| Website redesign + honeypot + catalog package | **23 passed** |
| Backend branding/home/freeze/ops/delivery/marketing/growth/creative caption | **64 passed** (navigation mesh assertions aligned to frozen shell reality) |
| Stripe TEST verify + subscriptions phase1 | **passed** (isolated fresh DB; no live charges) |
| Creative Studio D-ID SSML pronunciation | **passed** after AMICOR AI alias update |
| Signup offer page `$29` rejection assertion | **passed** (allows `$299` Operations copy) |
| Signup free-trial / access datetime path | **fails on `main` as well** — naive/aware datetime compare in `/api/nova/signup/me/access` (pre-existing; not introduced by rebrand) |
| Auth RBAC/session | **passes in isolation**; intermittent when sharing polluted sqlite DBs across large multi-suite runs |

## Production deployment status

**HOLD.** Staging / PR verification only. Public production publish waits on trademark clearance and owner acceptance per Issue #691.

## Additional spending

**$0**

## Rollback

Revert merge commit of this PR / reset branch to prior `main` SHA. No schema or Stripe ID mutations require reverse migrations.

## Bugbot follow-up (owner review on PR #692)

Addressed on branch after review of commit `1b18a32a`:

- Lowercase-safe brand/CTA matching; legacy `amicor nova` token → AMICOR AI
- Hashtag fallback `#AMICORAI` (retired `#AMICORNova`)
- Demo tenant idempotency via legacy org-name aliases
- Stripe TEST-only product **display** rename for existing lookup-key prices (IDs/amounts unchanged; LIVE metadata remains owner-gated)
- Operations discovery aliases include public `AMICOR Operations Agent`
- Notification subject, guided-demo narration, owner-fact, and aria-label duplicate-brand cleanup

## Remaining blockers

1. Trademark clearance confirmation before public production publish.
2. Controlled LIVE Stripe product display rename (Dashboard or gated script) without changing price IDs — not auto-applied.
3. Pre-existing signup access datetime TypeError on `main` (separate fix; not part of display rebrand; do not suppress tests).
4. Creative Studio commercial production readiness remains the next priority after this rebrand (Issue #691 §7).
