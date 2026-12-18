# AMICOR consolidated acceptance — 18 December 2026

This is a development-branch acceptance record. It is not production authorization.

## Branch and checkpoints

- Integration branch: `integration/amicor-consolidated-acceptance-20261218`
- Pull request: `#724`
- Reviewed starting head: `80b77d3a3d4694fdc40870726323733e4d1322d6`
- Base commercial commit on `main`: `a27616fd693994a170551c2ceda74f813202c142`
- Canonical production origin remains `https://amicor-health-isf.onrender.com`
- Growth origin remains `https://amicor-health-isf-py.onrender.com` and is not a deploy target
- Rollback if this branch is later deployed without authorization: restore the last owner-verified production commit, currently `a27616fd693994a170551c2ceda74f813202c142` unless production has moved

## PR #724 incorporation of #721, #722, and #723

Checked against the current integration branch after the session and webhook corrections.

| Source | Head | Ancestor of this branch | Files present | Router mounted once |
| --- | --- | --- | --- | --- |
| PR #721 commercial discovery, Batch 1, Batch 2 | `deaec916578d4c5b5827c4f6f2d18337641c3e25` | No. Later review corrections changed Batch 2, models, deliverables, router, schema, dashboard script, commercial page, Batch 2 tests, and Phase 2 notes. | All 31 files present | `nova_commercial_revenue_router` |
| PR #722 Software Factory | `ea65a0f30641b3f761443bbca4724d27220facd9` | Yes | All 17 files present. Later review corrections changed factory engine, models, router, schema, tests, `main.py`, enterprise routes, and dashboard script. | `nova_software_factory_router` |
| PR #723 Tax AI foundation | `11d8b5a30a5ebe19b40ed1495baeb40b681282b2` | Yes | All 6 files present. Later review corrections replaced the illustrative flat rate and extended the foundation tests. | `nova_tax_ai_router` |

No second copy of those routers is mounted. Enterprise payload fields `commercial_revenue`, `software_factory`, and `tax_ai` remain single fields.

## Corrections completed on this branch

- Commercial Revenue and MoneyMaker owner pages read the Workspace session through `/static/ux/sessionManager.js` and `/static/nova-owner-session.js`. An identity record alone is not a session. Pages no longer read `amicor_token` or `access_token`.
- MoneyMaker webhook verification uses only `STRIPE_MONEYMAKER_WEBHOOK_SECRET`. `STRIPE_WEBHOOK_SECRET` remains the Connect secret and does not authenticate MoneyMaker events.
- Both Enterprise dashboards are grouped into Revenue, Enterprise Management, Software and Engineering, and Financial Intelligence.
- Frozen Delivery, Nova Core, and Nova Freight paths were not modified on this branch relative to `main`.

## Local verification

- Combined commercial, MoneyMaker, owner-session, consolidated acceptance, factory, tax, enterprise financial intelligence, and Growth S2S suite before the remote Batch 3 commit: 102 passed.
- After rebasing onto the remote Batch 3 commit, Batch 3 plus Batch 2, MoneyMaker, owner-session, consolidated acceptance, factory, and tax: 53 passed. The commercial page keeps both the Workspace session reader and the restored Run commercial ops button.
- Growth pilot local suite: 74 passed.
- Browser checks on the local Commercial Revenue and MoneyMaker pages: signed-out Refresh status returned `401` and `Authentication required`. An identity record without `amicor_session` stayed signed out and still returned 401. Mobile width 390px kept the sign-in link and controls visible.
- Local Growth pilot rendered Revenue, Enterprise Management, Software and Engineering, and Financial Intelligence. The central enterprise probe stayed unauthenticated locally because the Growth enterprise service token is not bound in this environment. The MoneyMaker readback stayed visible.
- Health ISF Enterprise Dashboard divisions are in the branch renderer. The local Workspace dashboard stayed locked with `Session required` and `Token: missing`, so those headings were not visible without an owner session. No credentials were created or reset.
- `node --check` passed for `health-isf.js`, `nova-owner-session.js`, and `sessionManager.js`.
- Local MoneyMaker webhook with only `STRIPE_WEBHOOK_SECRET` set returned `webhook_not_configured`.
- Local MoneyMaker webhook with both secrets set rejected a Connect-secret signature as `invalid_signature` and accepted a dedicated-secret signature far enough to look up the checkout session.
- Software Factory internal demo executed builder `factory-builder`, independent reviewer `factory-reviewer`, testing `factory-tester`, and release `factory-release`. Release status was `owner_hold`. Deploy was not performed. Additional spend was 0.
- A `chief_of_staff` work order executed as `factory-chief-of-staff` and completed. The genuine inventory sequence is coordinated by `run_internal_demo`.
- Synthetic Tax AI, no real taxpayer data:
  - `SYN-TAXPAYER-001`: wages $42,000, standard deduction $16,100, taxable income $25,900, federal tax $2,863 by tax-table midpoint. Independent tax-table check also returned $2,863. Minnesota foundation tax $1,428. Not transmitted.
  - `SYN-TAXPAYER-002`: wages $88,000, standard deduction $32,200, taxable income $55,800, federal tax $6,203. Independent joint tax-table check also returned $6,203. Minnesota foundation tax $3,197. Not transmitted.
  - Minnesota results are foundation rate-schedule amounts. They are not filing-ready, and the M1 tax table is still required below $90,000 taxable income.

## TEST webhook configuration

Do not rotate secrets. Bind existing names only. This binding was not performed in this review.

1. In Stripe TEST mode, create a webhook endpoint for `https://amicor-health-isf.onrender.com/api/nova/moneymaker/webhook`.
2. Subscribe to `checkout.session.completed`, `checkout.session.async_payment_succeeded`, and `charge.refunded`.
3. Store the signing secret only in the existing `STRIPE_MONEYMAKER_WEBHOOK_SECRET` binding. Do not use `STRIPE_WEBHOOK_SECRET` for MoneyMaker.
4. Keep `MONEYMAKER_STRIPE_LIVE_AUTHORIZED` and `MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED` off.
5. TEST API use also requires the existing TEST secret key binding and `MONEYMAKER_STRIPE_TEST_API`.
6. Owner readiness: `GET /api/nova/commercial-revenue/payment-readiness`. The secret value is never returned.

## Production at this review

- Canonical `https://amicor-health-isf.onrender.com/api/health/live` reported deploy commit `a27616fd693994a170551c2ceda74f813202c142` on branch `main`.
- `GET /api/nova/commercial-revenue/status` returned 401 Authentication required.
- `POST /api/nova/moneymaker/webhook` returned `webhook_not_configured`.
- Growth origin `https://amicor-health-isf-py.onrender.com/api/health/live` reported deploy commit `90c75a4251867cc9ca4dd61118e43c04782bd5ca` on `fix/creative-studio-restore-page-20261031`.
- This integration branch is not deployed.

## Release sequence if later authorized

1. Saye and Sherita independently review this integration branch.
2. Separate merge approval into `main`.
3. Separate production deploy approval to the existing `amicor-health-isf` service.
4. Confirm LIVE flags remain off after deploy.
5. Bind the TEST webhook secret without rotation.
6. Separate approval before any LIVE charge, outreach, publishing, or tax transmission.

## Final commercial integration

PR #721 head `deaec916578d4c5b5827c4f6f2d18337641c3e25` and this branch diverged from `94274d8fcd45f43a7f63a6592bff9c12aef492a8`. The stronger PR #724 payment, offer, acceptance-evidence, and delivery-class corrections were kept. Missing PR #721 capabilities were restored: signed webhook ingest, owner expense recording, vault admission route, and expense-backed net reporting.

Batch 3 adds durable commercial operations windows with lease, recovery, idempotency, and emergency stop. Paid orders without stored inputs are reported as awaiting inputs. Automatic fulfillment and outreach stay off.

Batch 4 acceptance requires signed webhook verification, payment and offer matching, SSRF-safe public fetches, recovery, ACTUAL vault admission, expense reporting, factory leases, and both Enterprise dashboard strips.

## Baseline failures not introduced by this branch

These failed on base `94274d8f` and again on this branch:

1. `tests/test_auth_rbac.py::AuthRbacTests::test_dispatcher_persists_updates_and_history_timeline` — ride create auto-assigns a driver, then the test assigns `drivers[0]` and receives `Ride already has an assigned driver` or `Driver already has an active ride assignment`.
2. `tests/test_auth_rbac.py::AuthRbacTests::test_seeded_admin_login_and_me` — `/api/auth/me` returned `dispatcher` instead of `admin` when the shared app database already held another session. A fresh isolated run of this single test passed.
3. `tests/test_nova_core_v1_freeze.py::test_nova_core_v1_single_brain_and_trust_labels` — frozen home.js no longer contains `/api/nova/ask`.
4. `tests/test_nova_core_v1_freeze.py::test_nova_core_v1_navigation_mesh` — frozen workspace HTML no longer contains `href="/workspace">Health`.

Delivery, Driver 001, and Nova Core freeze surfaces were not changed to silence these baseline failures.

## Gates that remain closed

- Merge to main
- Production deploy
- Stripe LIVE charges
- Automatic outreach
- Credential rotation
- Real taxpayer collection or return transmission
- Additional spending

Product-by-product status is in `docs/AMICOR_ENGINEERING_PRODUCT_REGISTRY_20261218.md`.
