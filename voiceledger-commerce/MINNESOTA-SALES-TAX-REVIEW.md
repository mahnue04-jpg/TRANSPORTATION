# Minnesota sales-tax review — downloadable AMICOR software

**Status:** Owner review only. Live sales, Stripe live prices, and tax collection are not enabled.  
**Prepared:** 2026-12-03. This is not a tax opinion, a registration, or permission to charge customers.

## Proposed prices, not activated

| Product | Proposed price | Current sales state |
| --- | --- | --- |
| VoiceLedger Pro | $39 one-time | Disabled |
| CFSS Budget Co-Pilot | $199 one-time | Disabled. Fictional-data evaluation only. Not for sale. |

Do not create or activate these amounts as live Stripe prices until the owner approves the price, the license, and Minnesota tax registration.

## What Minnesota currently publishes

Sources checked on 2026-12-03:

- Minnesota Department of Revenue, Computer Software and Digital Products: https://www.revenue.state.mn.us/guide/computer-software-and-digital-products
- Minnesota Department of Revenue Fact Sheet 134, Computer Software (revised January 2023): https://www.revenue.state.mn.us/sites/default/files/2023-01/FS134.pdf
- Minnesota Statutes section 297A.61, including the rule that a sale includes prewritten computer software whether delivered electronically, by load and leave, or otherwise.

Published treatment that applies to this review:

- Prewritten, or canned, computer software is taxable tangible personal property in Minnesota.
- Delivery by download does not remove that tax. A one-time license to use a prewritten program is taxable.
- Custom software written for one purchaser's specifications is generally not taxable. VoiceLedger Pro and CFSS Budget Co-Pilot are offered as the same product to more than one customer, so they should be reviewed as prewritten software, not as custom software.
- Online-hosted software, where the customer does not receive the program, is described by the Department as not taxable. A browser preview that is only hosted is a different product from a downloadable ZIP. The paid offer in these release candidates is the downloadable package.

## Registration and collection configuration, still not done

These are requirements for the owner to review. This release does not submit them.

1. Confirm whether AMICOR HEALTH ISF LLC already has a Minnesota sales-and-use tax permit. Registration is started through the Department of Revenue e-Services system: https://www.revenue.state.mn.us/register-business
2. Register for retail sales of prewritten computer software before the first taxable sale. Do not treat the free hosted preview as that sale.
3. Choose tax-exclusive or tax-inclusive pricing. The proposed $39 and $199 amounts do not include a calculated tax line.
4. Identify the local jurisdiction rate and whether a downloaded sale is sourced to the business location or the customer location. A tax adviser has to confirm sourcing.
5. The isolated sandbox checkout sends `automatic_tax[enabled]=true` and uses the allowlisted tax codes. Stripe Tax was not enabled on the live account. The registration effective date remains January 1, 2027. Zero tax is allowed only before that date.
6. Plan return filing and remittance only after the permit and tax adviser confirm the obligation. This note does not set a filing frequency.

## Owner actions before any charge

1. Confirm AMICOR HEALTH ISF LLC's Minnesota sales-and-use tax account is active for retail sales of prewritten software.
2. Confirm the local jurisdiction rate that applies to the business location, and whether destination-based sourcing applies to a download.
3. Decide whether Stripe Tax, or another reviewed process, will calculate and remit Minnesota and local tax. No tax product is connected in this release.
4. Keep the customer price either tax-exclusive, with tax added, or tax-inclusive, and say which one on the receipt. Do not show a tax amount until that choice is approved.
5. Have a tax adviser confirm this reading before the first paid order. Department pages can change.

## What this release does not do

- It does not register AMICOR for sales tax.
- It does not turn on Stripe Tax.
- It does not collect, file, or remit tax.
- It does not treat a successful checkout redirect as a paid, taxed order.
