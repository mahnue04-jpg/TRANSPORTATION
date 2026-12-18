# AMICOR consolidated acceptance — 18 December 2026

This is a development-branch acceptance record. It is not production authorization.

## Branch and checkpoints

- Integration branch: `integration/amicor-consolidated-acceptance-20261218`
- Base commercial commit: `94274d8fcd45f43a7f63a6592bff9c12aef492a8`
- Canonical production origin remains `https://amicor-health-isf.onrender.com`
- Growth origin remains `https://amicor-health-isf-py.onrender.com` and is not a deploy target
- Rollback if this branch is later deployed without authorization: restore the last owner-verified production commit, currently `a27616fd693994a170551c2ceda74f813202c142` unless production has moved

## TEST webhook configuration

Do not rotate secrets. Bind existing names only.

1. In Stripe TEST mode, create a webhook endpoint for `https://amicor-health-isf.onrender.com/api/nova/moneymaker/webhook`.
2. Subscribe to `checkout.session.completed`, `checkout.session.async_payment_succeeded`, and `charge.refunded`.
3. Store the signing secret in the existing `STRIPE_MONEYMAKER_WEBHOOK_SECRET` binding. `STRIPE_WEBHOOK_SECRET` remains the fallback already used by MoneyMaker.
4. Keep `MONEYMAKER_STRIPE_LIVE_AUTHORIZED` and `MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED` off.
5. TEST API use also requires the existing TEST secret key binding and `MONEYMAKER_STRIPE_TEST_API`.
6. Owner readiness: `GET /api/nova/commercial-revenue/payment-readiness`. The secret value is never returned.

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
