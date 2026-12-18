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

## Gates that remain closed

- Merge to main
- Production deploy
- Stripe LIVE charges
- Automatic outreach
- Credential rotation
- Real taxpayer collection or return transmission
- Additional spending
