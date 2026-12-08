# Private software-delivery credential binding

Commercial sale: **BLOCKED**. This document does not authorize live Stripe activation, purchase buttons, or production deploy.

## Goal

Bind the owner-created restricted R2 credential and a separate D1 query token to the isolated validation service **without exposing secret values** in git, chat, PR comments, or public health responses.

## Allowed resources

| Resource | Value |
|---|---|
| R2 bucket | `amicor-software-delivery` |
| D1 database | `amicor-software-entitlements` (`eafd86a8-3200-4b7d-b740-a0af4217c24e`) |
| Validation service only | `voiceledger-checkout-validation-562` |
| Render service id (Starter $7) | `srv-dcbo2ak9v7es73c0bcfg` |
| Public host | `https://voiceledger-checkout-validation-562.onrender.com` |
| Endpoint | `https://57e1b0605e486e74e990e23fbf815276.r2.cloudflarestorage.com` |

Pin tip commit **`d3007076`** (or newer #611 HEAD) on this Starter only. Env **names** for Dashboard binding: see `RENDER-ENV-NAMES.md` (never paste secret values into git/chat).

Do **not** bind these variables on Operations, Receptionist, Studio, or production services. Do **not** reuse Operations/Studio/`amicor-prod` buckets.

## Binding steps (operator, offline from this agent)

1. Open the Cloudflare credential page for `amicor-software-delivery-staging`.
2. Use the page copy controls to paste into the Render secret fields for the validation service only.
3. Create a **separate** Account API token with D1 Edit on this account only. Never reuse the R2 secret as the D1 token.
4. Keep `VL_CHECKOUT_MODE=disabled` until a later explicit owner approval for TEST checkout.
5. Restart is automatic when Render secrets are saved. Confirm `/health` reports:
   - `checkout_enabled: false`
   - `production_checkout: false`
   - `commercial_sale: BLOCKED`
   - `cloud_delivery: ready`
   - `values_exposed: false`
6. Never paste Access Key IDs, Secret Access Keys, D1 tokens, Stripe secrets, or download tokens into GitHub issues, PR comments, or chat.

## Local verification without secrets

```bash
cd voiceledger-commerce
SOFTWARE_DELIVERY_R2_ACCESS_KEY_ID=... \
SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY=... \
SOFTWARE_DELIVERY_R2_ENDPOINT=https://57e1b0605e486e74e990e23fbf815276.r2.cloudflarestorage.com \
SOFTWARE_DELIVERY_R2_BUCKET=amicor-software-delivery \
SOFTWARE_DELIVERY_D1_ACCOUNT_ID=57e1b0605e486e74e990e23fbf815276 \
SOFTWARE_DELIVERY_D1_DATABASE_ID=eafd86a8-3200-4b7d-b740-a0af4217c24e \
SOFTWARE_DELIVERY_D1_API_TOKEN=... \
python3 verify_delivery_credentials.py
```

The verifier prints presence, fingerprints, and pass/fail only. It does not echo secret values. Network probes stay disabled in this offline tool.

## Automated regressions

```bash
python3 -m unittest discover -s voiceledger-commerce -p 'test_*.py' -v
```

Package integrity, product isolation, chargeback revocation, recovery/refund window, and credential redaction are covered offline.
