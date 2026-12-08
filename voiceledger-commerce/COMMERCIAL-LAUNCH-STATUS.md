# VoiceLedger Pro commercial launch

**Status:** Approved for launch preparation. Customer checkout is closed.

## Approved offer

VoiceLedger Pro is a downloadable offline ledger. Personal and Business each have a $39 USD one-time license before applicable tax. The free hosted preview is available separately.

The two records below were read back in the Amicor Nova live Stripe catalog. Both products and prices are inactive.

| License | Product ID | Price ID | Price lookup key | Stripe tax code |
| --- | --- | --- | --- | --- |
| Personal | `prod_AmicorVoiceLedgerPersonal` | `price_1UkFGbBCDlIbm4gmCUly8mmN` | `voiceledger_pro_personal_usd_3900` | `txcd_10202000` |
| Business | `prod_AmicorVoiceLedgerBusiness` | `price_1UkFH5BCDlIbm4gm3PyVxOSQ` | `voiceledger_pro_business_usd_3900` | `txcd_10202003` |

The tax codes match the sandbox products that passed the TEST purchase rehearsals. Minnesota classifies prewritten software as taxable, including a license delivered by download. The company records a Minnesota Sales and Use Tax account opening date of January 1, 2027. Stripe registration `taxreg_1UkFS5BCDlIbm4gmn1Gk5svg` was scheduled and read back in live mode for January 1, 2027 at midnight Central (06:00 UTC), after the owner confirmed the existing state registration.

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
| Production fulfillment | The separate production entry point connects authorization, capture, purchase recovery, downloads, and Stripe reversals. Local integration tests use simulated Stripe events and a separate order database. |
| Activation gates | Bind live credentials and the dedicated database, verify the approved private package, validate live webhook configuration, and confirm production hosting before opening checkout. The catalog is inactive and the tax registration is scheduled. |

The private commercial review ZIP is available for owner review. The staging download service continues to serve the pinned evaluation package for its existing TEST purchases.

## Production checkout integration

The production entry point is `production_api:app` in `voiceledger-commerce`.
Keep `VL_PROD_NEW_SALES=disabled` through deployment validation. The separate
TEST service continues to use `api:app`.

Provision and bind a dedicated Cloudflare D1 database for production. The
application rejects the existing TEST database ID. Configure the live Stripe
key and signing secret, the scheduled registration ID, the D1 account,
database and token, and the exact hosted HTTPS origin with the `VL_PROD_*`
settings in `production_runtime.py`. Provide an absolute path to the private
ZIP and its approved SHA-256 and version. Run `production_operator.py migrate`
against the production database with sales closed. Deliveries verify the
ZIP checksum on every download.

Configure the signed live webhook at `/api/voiceledger/stripe/webhook` for
`checkout.session.completed`, `payment_intent.succeeded`, `charge.refunded`,
and `charge.dispute.created`. A card authorization is captured only after
verifying the Minnesota address, active registration, approved price and tax.
The package and license require the full verified capture. To reissue a lost
code, verify the customer privately and use `production_operator.py recover`.
Closed sales prevent new authorizations and captures while leaving verified
paid orders and reversals serviceable.

- [Stripe Checkout authorization and capture](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method)
