# Hosted staging delivery acceptance

Commercial sale: **BLOCKED**. Checkout stays disabled. This gate does not deploy the service and does not enable a purchase button.

## Service

The only service that may receive the software-delivery variables is `voiceledger-checkout-validation-562`. Do not save them on `nova-receptionist-staging-h799` or any Operations service. Saving environment variables restarts that service. Do not save until the restricted D1 token below exists and `VL_CHECKOUT_MODE` remains `disabled`.

## Required variables

| Name | Required value |
|---|---|
| `SOFTWARE_DELIVERY_R2_ACCESS_KEY_ID` | Access Key ID for `amicor-software-delivery-staging` |
| `SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY` | Secret Access Key from that same credential |
| `SOFTWARE_DELIVERY_R2_ENDPOINT` | `https://57e1b0605e486e74e990e23fbf815276.r2.cloudflarestorage.com` |
| `SOFTWARE_DELIVERY_R2_BUCKET` | `amicor-software-delivery` |
| `SOFTWARE_DELIVERY_D1_ACCOUNT_ID` | `57e1b0605e486e74e990e23fbf815276` |
| `SOFTWARE_DELIVERY_D1_DATABASE_ID` | `eafd86a8-3200-4b7d-b740-a0af4217c24e` |
| `SOFTWARE_DELIVERY_D1_API_TOKEN` | Separate Account API token with D1 Edit on this account only |

The R2 API token and the R2 secret are not the D1 token. The Wrangler login is not copied into the service.

## Pass conditions

1. `GET /health` reports checkout disabled, production checkout false, `commercial_sale: BLOCKED`, `values_exposed: false`, and `cloud_delivery: ready` once all seven variables are bound.
2. Health and operator tooling never echo Access Key IDs, Secret Access Keys, D1 tokens, Stripe secrets, or download tokens. Use `CREDENTIAL-BINDING.md` and `verify_delivery_credentials.py`.
3. The restricted R2 credential reads both private packages and matches their SHA-256 values: VoiceLedger Pro `1.7.0-rc.1` is 61,347 bytes and CFSS Budget Co-Pilot `1.4.0-rc.1` is 48,742 bytes.
4. The same credential receives HTTP 403 for `amicor-nova-operations-prod`, `amicor-nova-studio-staging`, and `amicor-prod`.
5. The D1 token, without the Wrangler login, reads both entitlement rows. A voluntary refund after 14 days does not revoke. A chargeback revokes later downloads. The other product's row does not change. Durable `delivery_events` rows record persist/deliver/revoke without raw tokens.
6. No live Stripe key, paid plan upgrade, public bucket, or purchase button is introduced.

The hosted checkout modules call the private R2 and D1 runtime when all seven variables are present. Checkout stays disabled unless `VL_CHECKOUT_MODE` is `test`. Current result: hosted execution is **BLOCKED** until those variables are saved on `voiceledger-checkout-validation-562` and checkout mode is still `disabled`.
