# AMICOR consolidated release acceptance — 18 December 2026

Prepared for Saye and Sherita. This is a development-branch acceptance record. It is not production authorization, merge authorization, webhook-binding authorization, or LIVE-charge authorization.

## Decision

The integration branch is reviewable. It is not ready for merge, deploy, webhook binding, LIVE charges, outreach, or tax transmission.

AMICOR's first legitimate customer revenue remains blocked. There is no verified actual settlement. Actual revenue is 0. The production MoneyMaker webhook is unbound. Stripe LIVE stays off. The published Growth pilot still shows an inaccurate LIVE checkout footer. This branch is not on either production origin.

## Branch and checkpoints

- Integration branch: `integration/amicor-consolidated-acceptance-20261218`
- Pull request: `#724`, open, mergeable, not merged
- Reviewed starting head: `06398d03399be6530924cb5234edefff5d44b42c`
- Acceptance corrections commit: `8289f3d9efbcd4cac813888e63ae74149de4da89`
- Base on `main`: `a27616fd693994a170551c2ceda74f813202c142`
- Canonical production origin: `https://amicor-health-isf.onrender.com` at `a27616fd693994a170551c2ceda74f813202c142` on `main`
- Growth Python origin: `https://amicor-health-isf-py.onrender.com` at `90c75a4251867cc9ca4dd61118e43c04782bd5ca` on `fix/creative-studio-restore-page-20261031`
- Published Growth pilot: `https://nova-growth-pilot.apps.grok.bot/`
- Rollback if this branch is later deployed without authorization: restore the last owner-verified production commit, currently `a27616fd693994a170551c2ceda74f813202c142` unless production has moved

## Independent review of PRs #721, #722, and #723

Checked against the remote integration branch at `06398d03399be6530924cb5234edefff5d44b42c`, then against the acceptance corrections on this branch.

| Source | Head | Ancestor of this branch | Files present | Router mounted once |
| --- | --- | --- | --- | --- |
| PR #721 commercial discovery, Batch 1, Batch 2 | `deaec916578d4c5b5827c4f6f2d18337641c3e25` | No. Later review corrections changed Batch 2, models, deliverables, router, schema, dashboard script, commercial page, MoneyMaker page, Batch 2 tests, workflow, and Phase 2 notes. | All 31 files present | `nova_commercial_revenue_router` |
| PR #722 Software Factory | `ea65a0f30641b3f761443bbca4724d27220facd9` | Yes | All 17 files present. Later review corrections changed factory engine, models, router, schema, tests, `main.py`, enterprise routes, and dashboard script. | `nova_software_factory_router` |
| PR #723 Tax AI foundation | `11d8b5a30a5ebe19b40ed1495baeb40b681282b2` | Yes | All 6 files present. Later review corrections changed the foundation, router, `main.py`, and foundation tests. | `nova_tax_ai_router` |

No second copy of the MoneyMaker, commercial, factory, or Tax AI routers is mounted. Frozen Delivery, Nova Core, Nova Freight, and Receptionist paths were not modified on this branch relative to `main`.

## Corrections completed in this acceptance pass

- The Software Factory owner page now reads the Workspace session through `/static/ux/sessionManager.js` and `/static/nova-owner-session.js`. It no longer reads `amicor_token` or `access_token`. An identity record alone is not a session.
- The local Growth pilot footer no longer claims that $49 / $99 pricing is authorized for LIVE checkout while `stripe_live_authorized` is false. The corrected footer says the offers stay in TEST checkout and Stripe LIVE stays off until owner authorization.
- Branch website catalog, Growth, launch-status, products, and store copy no longer claim live Stripe checkout. Checkout stays in the signed-in Growth workspace. Stripe LIVE stays off until owner authorization. The $49 and $99 offers are unchanged.
- The published Growth pilot was not redeployed. Its live footer still says commercial $49 / $99 pricing is authorized for LIVE checkout when safeguards pass, while the same page shows TEST mode and Stripe LIVE off.

## Regression results on the corrected branch

These results are from the working tree that contains the session, footer, and website corrections.

- Consolidated pytest suite covering commercial revenue, Phases 1 and 2, review corrections, mission, Batch 1, Batch 2, Batch 3, MoneyMaker, owner session, consolidated acceptance, enterprise financial intelligence, Growth S2S, Software Factory, Tax AI, and Creative Studio internal production: 108 passed.
- MoneyMaker pilot unittest: 5 passed.
- Growth pilot local suite: 74 passed.
- `node --check` passed for `health-isf.js`, `nova-owner-session.js`, and `sessionManager.js`.

## Authenticated Enterprise dashboards

Local Health ISF, signed in as the existing local admin:

- Unauthenticated `/api/enterprise/dashboard` returned 401.
- Signed-in admin dashboard returned 200 with `revenue`, `enterprise_management`, `software_and_engineering`, and `financial_intelligence`.
- The browser showed those four headings on desktop and mobile.
- Connected strips included Commercial Revenue, MoneyMaker, Software Factory, Tax AI, Growth, and Operations.
- Financial Intelligence showed LIVE settled unavailable, actual $0.00, and Tax AI transmission off.
- Dispatcher dashboard returned 200. Dispatcher commercial owner status returned 403.
- Rider dashboard returned 403.

Local Growth pilot:

- The page rendered Revenue, Enterprise Management, Software and Engineering, and Financial Intelligence.
- `stripe_live_authorized` was false. The status line showed Stripe LIVE off.
- Central readback showed `preflight 200` and `dashboard_http 401`.
- The owner action remained the missing `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN`.

Production:

- Canonical enterprise dashboard returned 401 without a session.
- Published Growth `/api/dashboard` returned 401 without identity.
- Authenticated production views of either dashboard were not completed. No owner session was available, and no password was reset.

## MoneyMaker session, webhook, reconciliation, and fulfillment

- MoneyMaker, Commercial Revenue, Software Factory, and Tax AI owner routes returned 401 without a session.
- An opaque identity-only token returned 401 on MoneyMaker status.
- Signed-in MoneyMaker, Commercial Revenue, and Software Factory pages returned HTTP 200 on Refresh status.
- Local MoneyMaker webhook with only `STRIPE_WEBHOOK_SECRET` returned `webhook_not_configured`.
- Local MoneyMaker webhook with both secrets rejected a Connect-secret signature as `invalid_signature`.
- A dedicated-secret signature reached session lookup and returned `unknown_session` for an unbound test session.
- Production `POST /api/nova/moneymaker/webhook` returned `webhook_not_configured`.
- Payment mode stayed `SIMULATED`. `stripe_live_authorized` stayed false. LIVE charges stayed disabled.
- Unpaid order `mmord_f87c0f0a2e62` was refused by MoneyMaker fulfill and commercial deliver with `unpaid`.
- Payment reconciliation stayed true with 1 order, 0 payments, and LIVE charges off.
- Automatic outreach on MoneyMaker and Commercial Revenue returned 403 and sent nothing.

## Growth LIVE status

The inaccurate indicator was the Growth footer. While the badge said TEST mode and the status line said Stripe LIVE off, the published footer said commercial $49 / $99 pricing is authorized for LIVE checkout when safeguards pass.

On this branch, that footer now follows `stripe_live_authorized`. Local verification showed:

- Badge: Supervised customer pilot · TEST mode · no live charges
- Footer: Commercial $49 / $99 offers stay in TEST checkout. Stripe LIVE stays off until owner authorization.
- Status: Stripe LIVE off

The published pilot still shows the old footer. Correcting the live page requires a separately authorized Growth deploy. This review did not deploy.

## Integration across MoneyMaker, Commercial Revenue, Software Factory, Chief of Staff, Tax AI, and Enterprise

- Signed-in owner APIs for commercial status, payment readiness, reconciliation, financial report, MoneyMaker status, factory status, and Tax AI foundation returned 200.
- Enterprise payload included commercial revenue, MoneyMaker, Growth, Operations, Software Factory, Tax AI, and financial intelligence.
- Factory status showed 4 work orders, 3 completed, 1 owner hold, deploy unauthorized, and additional spend 0.
- A fresh local factory demo completed builder `factory-builder`, reviewer `factory-reviewer`, testing `factory-tester`, and held release as `factory-release`.
- A `chief_of_staff` work order executed as `factory-chief-of-staff` and completed.
- Tax AI synthetic calculations returned 286300 cents and 620300 cents. Transmission stayed false. Transmit returned 403 `foundation_blocks_transmission`.
- Growth readback still cannot load the central enterprise dashboard until the service token is bound.

## Production at this review

- Canonical `/api/health/live` reported deploy commit `a27616fd693994a170551c2ceda74f813202c142` on branch `main`.
- `GET /api/nova/commercial-revenue/status` and `GET /api/nova/moneymaker/status` returned 401.
- `GET /api/nova/software-factory/status` and `GET /api/nova/tax-ai/status` returned 404 because this branch is not deployed.
- `POST /api/nova/moneymaker/webhook` returned `webhook_not_configured`.
- Growth origin `/api/health/live` reported deploy commit `90c75a4251867cc9ca4dd61118e43c04782bd5ca`.
- `https://getamicor.com/` returned 403 from this environment.

## TEST webhook configuration

Do not rotate secrets. Bind existing names only. This binding was not performed in this review.

1. In Stripe TEST mode, create a webhook endpoint for `https://amicor-health-isf.onrender.com/api/nova/moneymaker/webhook`.
2. Subscribe to `checkout.session.completed`, `checkout.session.async_payment_succeeded`, and `charge.refunded`.
3. Store the signing secret only in the existing `STRIPE_MONEYMAKER_WEBHOOK_SECRET` binding. Do not use `STRIPE_WEBHOOK_SECRET` for MoneyMaker.
4. Keep `MONEYMAKER_STRIPE_LIVE_AUTHORIZED` and `MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED` off.
5. TEST API use also requires the existing TEST secret key binding and `MONEYMAKER_STRIPE_TEST_API`.
6. Owner readiness: `GET /api/nova/commercial-revenue/payment-readiness`. The secret value is never returned.

## Release sequence if later authorized

1. Saye and Sherita independently review this integration branch.
2. Separate merge approval into `main`.
3. Separate production deploy approval to the existing `amicor-health-isf` service.
4. Confirm LIVE flags remain off after deploy.
5. Bind the TEST webhook secret without rotation.
6. Separate approval before a Growth pilot deploy, LIVE charge, outreach, publishing, or tax transmission.

## Gates that remain closed

- Merge to main
- Production deploy
- Growth pilot deploy
- Stripe LIVE charges
- MoneyMaker webhook binding
- Automatic outreach
- Credential rotation
- Real taxpayer collection or return transmission
- Additional spending

Product-by-product status is in `docs/AMICOR_ENGINEERING_PRODUCT_REGISTRY_20261218.md`.
