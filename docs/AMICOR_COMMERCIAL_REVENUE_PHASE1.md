# AMICOR commercial revenue — Phase 1

December 18, 2026 commercial-first coordination on the existing TRANSPORTATION stack.

## What this phase adds

- Private-sector paying customers rank ahead of other pipeline work.
- Growth acquisition, MoneyMaker qualification/proposal/checkout, Operations fulfillment reporting, and Work & Revenue discovery stay on their existing paths.
- Government procurement monitoring (SAM.gov and Minnesota OSP) stays preserved. This phase reports monitor status and does not fetch those sources.
- Verified commercial past-performance records require owner verification, private-sector scope, actual-lane evidence, and an evidence reference. Public claims stay off.
- Actual, TEST, and simulated revenue are tracked in separate lanes. Simulated and TEST amounts are not actual revenue.

## Surfaces

- API: `/api/nova/commercial-revenue/*` (owner-gated)
- Owner page: `/nova/commercial-revenue`
- Enterprise Dashboard field: `commercial_revenue` on `/api/enterprise/dashboard`

## Gates that remain closed

- Stripe LIVE charges
- Automatic outreach
- Paid API calls
- Production deploy
- Public past-performance claims

## Review

Implementation stays on a development branch until Saye and Sherita complete independent review. Production authorization is a separate owner decision.
