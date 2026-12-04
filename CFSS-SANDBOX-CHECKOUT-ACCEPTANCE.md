# Sandbox checkout acceptance contract — 2026-12-03

Owner approved both business and personal use, Minnesota only, effective January 1, 2027, tax-exclusive one-time USD prices, no new expense or live changes.

Use the server-side allowlist below. Never accept a price ID or amount supplied by the browser. Persist SKU, customer-use classification, price ID and expected subtotal on each order before fulfillment. Keep each product's database, delivery package and entitlement namespace separate. Require a TEST credential, TEST Checkout session and signed non-live event; refuse live mode. Enable automatic_tax and require billing address collection. Enforce Minnesota-only eligibility server-side, including after Stripe retrieves the billing address; never deliver to an out-of-scope address. A billing-address UI alone is not a geographic enforcement control.

Validate retrieved session: complete, paid, one-time, USD, exactly one allowed line item and quantity one, expected price ID, product ID and unit amount, matching order metadata and customer, automatic tax enabled and complete, subtotal equal to expected base price, nonnegative integer tax, zero unapproved discounts/shipping, total equal to subtotal plus tax. Do not trust a redirect. Reject missing/inconsistent fields and unknown classification. Allow zero tax only when appropriate for the simulated date or documented exemption; verify positive Minnesota standard-rated tax using a future-date sandbox calculation and verify real checkout tax separately when registration is active. Never move the approved scheduled registration earlier just to pass a test.

Required tests: personal/business selection, unknown variant, price substitution, cross-product entitlement, subtotal/tax/total mismatch, outside-MN destination, unpaid and declined sessions, forged/duplicate webhook, replay, expired download, refund/dispute revocation, recovery and restart durability. Use synthetic customer data. No public route, live price, live payment, production merge, new hosting resource or real email. A sandbox payment without signed fulfillment is not end-to-end acceptance. CFSS additionally requires professional review.

The isolated checkout in cfss-commerce calls the allowlist. It has no public route. Offline tests use a fake gateway. No Stripe sandbox purchase has been executed: the only connected Stripe account is live, and it was not called. Professional review remains unsigned.

| Use | Product | Price | USD cents | Tax code |
|---|---|---|---:|---|
| business | prod_VkF76eTNTXftWn | price_1UikdCBCDlIbm4gmvxRofmdO | 19900 | txcd_10202003 |
| personal | prod_VkF70Dnea6JLQB | price_1UikdDBCDlIbm4gmYbGjZBKP | 19900 | txcd_10202000 |
