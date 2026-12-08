# VoiceLedger Pro commercial launch

**Status:** Approved for launch preparation. Customer checkout is closed.

## Approved offer

VoiceLedger Pro is a downloadable offline ledger. Personal and Business each have a $39 USD one-time license before applicable tax. The free hosted preview is available separately.

The two records below were read back in the Amicor Nova live Stripe catalog. Both products and prices are inactive.

| License | Product ID | Price ID | Price lookup key | Stripe tax code |
| --- | --- | --- | --- | --- |
| Personal | `prod_AmicorVoiceLedgerPersonal` | `price_1UkFGbBCDlIbm4gmCUly8mmN` | `voiceledger_pro_personal_usd_3900` | `txcd_10202000` |
| Business | `prod_AmicorVoiceLedgerBusiness` | `price_1UkFH5BCDlIbm4gm3PyVxOSQ` | `voiceledger_pro_business_usd_3900` | `txcd_10202003` |

The tax codes match the sandbox products that passed the TEST purchase rehearsals. Minnesota classifies prewritten software as taxable, including a license delivered by download. The company records a Minnesota Sales and Use Tax account opening date of January 1, 2027. The read-only Stripe registration list returned no registrations when the live catalog was prepared.

- [Minnesota Department of Revenue software guidance](https://www.revenue.state.mn.us/guide/computer-software-and-digital-products)
- [Stripe Tax setup](https://docs.stripe.com/tax/set-up)
- [Stripe downloadable software tax codes](https://docs.stripe.com/tax/tax-codes)

## Release evidence

| Item | Verified state |
| --- | --- |
| Private commercial review ZIP | VoiceLedger Pro 1.7.0-rc.1. SHA-256 `92894e2c72ef79281714c4819ec0e3509af43f522773c845e2ade70e332d3745`. Reproducible build, browser acceptance and release checks passed. |
| TEST delivery | Personal and Business Stripe sandbox payments, private downloads, refund and dispute revocation, signed event replays, and support-assisted recovery passed. |
| Hosted checkout | The validated application and its entitlement tables are TEST-only. Staging customer checkout is closed. |
| Live payment checks | The production payment module validates the active Stripe catalog, effective Minnesota registration, a Minnesota billing address, positive calculated tax, the full card capture, and the unreversed Stripe charge. The checks have local regression coverage. |
| Live payment readiness | Requires a separate production checkout and fulfillment deployment, a verified Minnesota tax setup for the effective date, and a private object matching the final release checksum. |

The private commercial review ZIP is available for owner review. The staging download service continues to serve the pinned evaluation package for its existing TEST purchases.

## Production checkout integration

Stripe Checkout uses card authorization with manual capture. Before capturing,
verify the server-retrieved order, Minnesota billing address, registration,
price, positive tax and amount. Verify full capture and no reversal before
granting the license or ZIP. Keep live order records and webhook configuration
isolated from TEST. The production payment checks do not use the staging
webhook endpoint or grant a license on their own.

- [Stripe Checkout authorization and capture](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method)
