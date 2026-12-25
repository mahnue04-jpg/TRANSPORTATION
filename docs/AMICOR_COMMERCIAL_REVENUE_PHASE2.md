# AMICOR commercial revenue — Phase 2

Development-branch continuation of the December 18 commercial-first directive. This document is a release preparation record. It is not production authorization.

## Added on this branch

- Sales pipeline stages: discovery, qualification, proposal, customer acceptance, payment, fulfillment, approved reference.
- Opportunity handoffs across Growth, Work & Revenue, MoneyMaker, Operations, Creative Studio, and Receptionist.
- Duplicate prevention by organization, company, and offer.
- Buyer follow-up tracking as owner tasks. Follow-ups do not send messages.
- Catalog quotations for the existing $29 MoneyMaker inspection, $49 Growth audit, $99 Growth monthly marketing, and $49 Creative Studio commercial.
- Fulfillment assignment to the owning agent. Simulated delivery only.
- Seven-agent board covering Growth, Work & Revenue, Creative Studio, Operations, Receptionist, Communications, and Casting.
- Commercial revenue strip on the Health ISF Enterprise Dashboard and on the Central Intelligence commercial-products snapshot.
- Permitted government monitoring probe: public Minnesota OSP pages, and SAM.gov only when `SAM_GOV_API_KEY` is already configured.

## Gates that remain closed

- Stripe LIVE charges
- Automatic outreach
- Paid API calls
- Production merge and deploy
- Public past-performance claims
- Receptionist live telephony

## Owner approval required before production

Saye and Sherita must independently review this branch and record approval for each of the following. None of these approvals is granted by this document.

1. Merge of `cursor/commercial-revenue-phase1-ace8` into `main`.
2. Production deploy of the merged commit to the existing Health ISF host.
3. Any Stripe LIVE flag, including MoneyMaker, Growth, and Creative Studio.
4. Any first LIVE customer charge.
5. Any outbound buyer contact, including Receptionist calls or messages.
6. Any SAM.gov fetch that uses a configured key on the production host.
7. Any public past-performance claim.
8. Restoration of the Receptionist runtime onto Health ISF, which remains a separate unmerged package.

## Shortest route to a first paying customer

1. Owner review and merge approval.
2. Owner-authorized production deploy.
3. Confirm the existing Growth $49 website audit or $49 Creative Studio commercial checkout on the production host, with LIVE billing still owner-gated.
4. A buyer completes a signed-in checkout only after the owner separately authorizes LIVE charges.
5. Record the settlement in the actual revenue lane and, after delivery, an owner-verified past-performance record.

Simulated and TEST completions are not a paying customer.

## Independent review corrections

- Simulated Stripe clients are bound to a service instance or request context. Concurrent conversions do not share a process-wide override. MoneyMaker HTTP requests create their own simulated client.
- Verified historical LIVE settlements stay in the ACTUAL lane when new LIVE charges are not authorized. Charge permission is reported separately. The Enterprise financial strip reports a historical settlement only from a verified MoneyMaker ops total and still does not authorize new charges.
- LIVE checkout requires consent kind `genuine`. Legacy authorized rows with consent kind `none` are `legacy_unverified` and are not treated as genuine.
- Agent `connected` is true only with runtime evidence for that organization. Without that evidence the status is `unverified` or `unknown`.
- Simulated commercial conversion uses an isolated simulated prospect and does not mark genuine customer fulfillment.
- Refunds remove the settlement from actual revenue, keep the refunded amount, and a second refund returns the existing refund.

## Commercial discovery, intelligence, and acquisition

Added on this branch after `fcee8377`:

- Owner-gated opportunity discovery across the existing offer catalog, stored Work & Revenue records, and Growth public-directory buyer leads.
- Every accepted opportunity records source, availability, compensation when disclosed, eligibility, deadline, deliverables, estimated execution cost, and qualification score.
- Application fees, fraud signals, unsupported mandatory qualifications, and work AMICOR cannot deliver are rejected.
- Realistic first-customer offers rank ahead of large contracts with lower acceptance probability.
- Commercial intelligence uses catalog prices, stored records, and verified revenue lanes. External competitor prices and market statistics are omitted unless later verified from a permitted public source.
- Acquisition distinguishes prospective customers, consented contacts, active negotiations, and paying customers. Proposals are prepared for owner-reviewed delivery. Automatic outreach stays off.
- MoneyMaker, commercial revenue, and Work & Revenue owner pages have accurate titles and descriptions.

## Release and rollback

PR #720 was merged to `main` as `a27616fd693994a170551c2ceda74f813202c142` at `fcee8377`. This discovery branch is not merged and not deployed. At the 2026-12-18 3:20 PM CT check, canonical production still reported `20e576375f038d03348e5e2952ccba527f4b8aa6` on `https://amicor-health-isf.onrender.com`, and `/api/nova/commercial-revenue/status` was still 404. Growth and website origin remain `https://amicor-health-isf-py.onrender.com` at `90c75a4251867cc9ca4dd61118e43c04782bd5ca`.

If a later authorized deploy of this branch fails acceptance:

1. Keep Stripe LIVE flags and automatic outreach off.
2. If production is still `20e576375f038d03348e5e2952ccba527f4b8aa6`, leave that successful MoneyMaker release in place.
3. If production has moved to the merged #720 commit `a27616fd693994a170551c2ceda74f813202c142` or `fcee8377`, roll canonical Render back to that merged release rather than this unmerged discovery branch.
4. Do not deploy or rename `amicor-health-isf-py`.
5. Do not rotate existing secrets.
6. Previous pre-#719 checkpoint `ec23b5014fb3b55b0d2a11d67d2edb48d375f4ad` remains the earlier rollback record.

## Release acceptance checklist

Not accepted for production until Saye and Sherita record each item.

1. Review commit evidence on the discovery follow-up branch after merged PR #720.
2. Confirm commercial, MoneyMaker, Growth S2S, and financial-intelligence regressions.
3. Confirm frozen Nova Core, Delivery, and Freight paths are unchanged.
4. Confirm both production origins: MoneyMaker `https://amicor-health-isf.onrender.com`, Growth `https://amicor-health-isf-py.onrender.com`.
5. Confirm LIVE charge flags remain off.
6. Confirm automatic outreach remains off.
7. Separate approval for merge.
8. Separate approval for production deploy.
9. Separate approval before any first LIVE charge.
10. Separate approval before any outbound buyer contact.

## Batch 2 completion on this branch

Verified Batch 1 remains at `495236848d64a679eba6bf3fc66224b2d1a209eb`. Later Batch 2 work stays on this same pull request and does not rewrite that commit.

- Signed MoneyMaker webhooks can be ingested for TEST/SIMULATED events. Invalid signatures are rejected. Duplicate event ids return the original result. LIVE webhooks stay blocked without owner authorization.
- Consent remains classified as genuine, simulated, legacy_unverified, or none. Simulated consent cannot authorize LIVE checkout.
- Paid fulfillment requires a verified payment record. Operations writes a durable ops snapshot and a delivery row. Website assessment inspects supplied or fetched public HTML. Spreadsheet reconciliation computes duplicates and missing values. Workflow assessment maps steps and gaps. Research requires https sources and refuses unverified market statistics.
- Quality validation must pass before delivery. Failed execution is stored as `recovery_required` and can be retried up to three times.
- Customer acceptance is explicit. Retention, referral, and renewal queue only after acceptance. Revision can queue after delivery. Nothing is sent.
- The past-performance vault admits only owner-verified ACTUAL settlements after customer acceptance. TEST and simulated work are refused.
- Owners can record expenses with evidence references. Net equals actual revenue minus actual refunds minus recorded expenses. TEST and simulated amounts stay out of net.

## Production blocker corrections

- MoneyMaker checkout success and cancellation URLs use `https://amicor-health-isf.onrender.com/nova/moneymaker`.
- ACTUAL, TEST, and SIMULATED revenue stay in separate lanes.
- Simulated consent does not create a genuine customer record and cannot enter outreach or past performance.
- Growth and website enterprise probes stay on `https://amicor-health-isf-py.onrender.com`.
- Previous canonical rollback checkpoint: `ec23b5014fb3b55b0d2a11d67d2edb48d375f4ad`.
