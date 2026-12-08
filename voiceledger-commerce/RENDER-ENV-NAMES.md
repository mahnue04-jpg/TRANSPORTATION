# Render env names — VoiceLedger Starter `srv-dcbo2ak9v7es73c0bcfg`

Commercial sale remains **BLOCKED**. Never paste secret **values** into git or chat.

| Dashboard identity | Value |
|---|---|
| Service id | `srv-dcbo2ak9v7es73c0bcfg` |
| Service name | `voiceledger-checkout-validation-562` |
| Public host | `https://voiceledger-checkout-validation-562.onrender.com` |

Pin tip commit **`d3007076`** (or newer #611 HEAD that includes it) on this Starter only. After pin, `/health` should expose non-secret `deploy_commit` (from Render’s `RENDER_GIT_COMMIT`) for verification.

## TEST app (`api:app`) — required / expected names

| Name | Expected posture |
|---|---|
| `VL_CHECKOUT_MODE` | `disabled` until owner enables `test` after pin + ZIP verify |
| `VL_STRIPE_TEST_SECRET` | Restricted TEST key (`rk_test_` preferred; `sk_test_` accepted) |
| `VL_STRIPE_WEBHOOK_SECRET` | TEST webhook signing secret (`whsec_…`) |
| `VL_STRIPE_TEST_PRICE_ID` | Allowlisted TEST price id |
| `VL_CHECKOUT_SUCCESS_URL` | HTTPS success URL on this host |
| `VL_CHECKOUT_CANCEL_URL` | HTTPS cancel URL on this host |
| `VL_DATABASE_PATH` | Durable path (not system temp) |
| `VL_PRIVATE_PACKAGE_PATH` | Optional when `SOFTWARE_DELIVERY_*` cloud delivery is ready |
| `VL_STORAGE_BACKEND` | `d1` for customer TEST portal path |
| `VL_CUSTOMER_TEST_GATE` | Staging gate string, length ≥ 32 (customer checkout) |
| `SOFTWARE_DELIVERY_R2_ACCESS_KEY_ID` | R2 access key id |
| `SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY` | R2 secret |
| `SOFTWARE_DELIVERY_R2_ENDPOINT` | `https://57e1b0605e486e74e990e23fbf815276.r2.cloudflarestorage.com` |
| `SOFTWARE_DELIVERY_R2_BUCKET` | `amicor-software-delivery` |
| `SOFTWARE_DELIVERY_D1_ACCOUNT_ID` | `57e1b0605e486e74e990e23fbf815276` |
| `SOFTWARE_DELIVERY_D1_DATABASE_ID` | `eafd86a8-3200-4b7d-b740-a0af4217c24e` |
| `SOFTWARE_DELIVERY_D1_API_TOKEN` | Temporary D1 token — **revoke/replace after TEST** |

Webhook URL: `https://<this-host>/api/voiceledger/stripe/webhook`  
Events: `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `charge.refunded`, `charge.dispute.created`.

## Production app (`production_api:app`) — keep sales closed

Do **not** set `VL_PROD_NEW_SALES=enabled`. Names (separate live bindings only when later approved):  
`VL_PROD_NEW_SALES`, `VL_PROD_STRIPE_KEY`, `VL_PROD_SIGNING_SECRET`, `VL_PROD_TAX_REGISTRATION`, `VL_PROD_D1_ACCOUNT`, `VL_PROD_D1_DATABASE`, `VL_PROD_D1_TOKEN`, `VL_PROD_ORIGIN`, `VL_PROD_PACKAGE_FILE`, `VL_PROD_PACKAGE_SHA256`, `VL_PROD_PACKAGE_VERSION`.

Production D1 must **not** be the TEST database id above.

## After TEST purchases

1. Set `VL_CHECKOUT_MODE=disabled`.  
2. Revoke/replace the temporary seven-day Cloudflare D1 Edit token; prefer a database-scoped least-privilege token.  
3. Do not leave temporary Edit as permanent posture.
