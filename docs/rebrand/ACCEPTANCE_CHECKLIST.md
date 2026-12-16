# Rebrand acceptance checklist

Publish is blocked until every item is checked.

## Legal / ownership

- [ ] Trademark clearance for AMICOR / AMICOR AI customer use recorded by owner (date: ________)
- [ ] Legal entity remains AMICOR HEALTH ISF LLC on public company materials
- [ ] Owner confirms no additional spending / token rotation / new products in this change

## Functional preservation

- [ ] `/api/health` and `/api/health/readiness` pass on staging or production candidate
- [ ] Existing `/nova/*` and `/api/nova/*` routes still resolve (paths unchanged)
- [ ] Login / session behavior unchanged
- [ ] Stripe Checkout still uses prior price lookup keys / webhook paths
- [ ] Lead form accepts both new display product names and legacy Nova inquiry strings
- [ ] Pricing amounts unchanged ($9.99 / $49 / $99 / $299 Operations; Growth $49 / $99)
- [ ] Availability restrictions and security controls unchanged
- [ ] Delivery Driver 001 / ops Delivery nav untouched

## Customer-facing brand

- [ ] Public website shows AMICOR / AMICOR AI (no customer-facing “Nova” product family branding)
- [ ] Assistant identity shows AMICOR AI (not Mrs. Nova Brain)
- [ ] Enterprise / Growth commercial display names show AMICOR Growth / AMICOR AI as applicable
- [ ] Customer notification default subjects use AMICOR branding

## Evidence

- [x] Regression test log attached under `evidence/rebrand-2026-12-14/` (local brand suites + PR #694 CI green at `7acf0128`)
- [ ] Production post-deploy smoke evidence attached (after approved publish only)

## CI gate (agent)

- [x] PR #694 CI complete with no failures on tip `7acf0128` (2026-12-14 America/Chicago)
