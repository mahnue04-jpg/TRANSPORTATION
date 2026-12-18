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

## Production blocker corrections

- MoneyMaker checkout success and cancellation URLs use `https://amicor-health-isf.onrender.com/nova/moneymaker`.
- ACTUAL, TEST, and SIMULATED revenue stay in separate lanes.
- Simulated consent does not create a genuine customer record and cannot enter outreach or past performance.
- Growth and website enterprise probes stay on `https://amicor-health-isf-py.onrender.com`.
- Previous canonical rollback checkpoint: `ec23b5014fb3b55b0d2a11d67d2edb48d375f4ad`.
