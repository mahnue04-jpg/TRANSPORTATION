# Stripe TEST checkout status — VoiceLedger Pro 1.7.0-rc.1

**Checked:** 2026-12-03.

The Stripe session available to this engineering pass has one account, Amicor Nova (`acct_1URBfABCDlIbm4gm`), and it is in **livemode**. No test-mode account is connected.

No Stripe API call was made. The live account was not read or changed. The existing sandbox price IDs in the allowlist are wired into the isolated TEST checkout only. They were not created or activated by this pass.

Offline unit tests still exercise the TEST-only code with a fake Stripe gateway: signed webhooks, unpaid sessions, wrong price, duplicate events, expiring downloads, recovery, refunds, disputes, and entitlement revocation. Those tests reject keys that do not start with `sk_test_` and reject `livemode: true` events.

An actual Stripe TEST checkout still requires, before any charge:

1. A Stripe test-mode account or sandbox, separate from the live Amicor Nova account.
2. A test secret key (`sk_test_...`) in `VL_STRIPE_TEST_SECRET`.
3. A test webhook secret in `VL_STRIPE_WEBHOOK_SECRET`.
4. A test one-time price, created only after the owner approves the amount, stored in `VL_STRIPE_TEST_PRICE_ID`.
5. A private package path, a persistent database path, and HTTPS success and cancel URLs.

The isolated TEST checkout sends `automatic_tax[enabled]=true` and requires a billing address. Zero tax is accepted only before the Minnesota registration date of January 1, 2027. Stripe Tax was not enabled on the live account. Success URLs do not grant a download. Only a signed test webhook that retrieves a paid session can create an entitlement. No sandbox card payment, decline, or refund was executed.
