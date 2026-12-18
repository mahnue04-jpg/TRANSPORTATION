# AMICOR engineering product registry — 18 December 2026

Prepared for Sherita's engineering portfolio review. This registry records observed status only. It does not assign completion percentages.

Status labels used here: `completed`, `deployed`, `tested`, `blocked`, `pending`.

- `deployed` means the product is on a currently running production origin.
- `tested` means this consolidated review ran local checks or genuine execution for that product.
- `completed` means the requested development slice for this review is finished on the integration branch and is not a production claim.
- `blocked` means an owner decision or external authorization is required before the next step.
- `pending` means this review did not finish the product's remaining work, or did not re-verify it.

Production origins checked in this review:

- Canonical Health ISF: `https://amicor-health-isf.onrender.com` at `a27616fd693994a170551c2ceda74f813202c142`
- Growth Python origin: `https://amicor-health-isf-py.onrender.com` at `90c75a4251867cc9ca4dd61118e43c04782bd5ca`
- Integration branch `integration/amicor-consolidated-acceptance-20261218` is not deployed

## Review products

| Product | Status | Evidence from this review |
| --- | --- | --- |
| Commercial Revenue | tested | Included from PR #721 with later review corrections. Owner page now uses the Workspace session. Local commercial, Batch 1, Batch 2, payment, fulfillment, and refund tests passed. Not deployed. Merge remains blocked pending Saye and Sherita. |
| MoneyMaker | tested | Owner page now uses the Workspace session. Dedicated webhook secret isolation passed locally. Payment, refund, fulfillment, and scheduler regression tests passed. Production webhook still returns `webhook_not_configured`. LIVE charges stay blocked. |
| Software Factory | tested | PR #722 head is an ancestor of this branch. Genuine internal demo completed builder, independent review, and testing, then held release. The factory owner page still reads the legacy token keys. Not deployed. |
| Chief of Staff | tested | `run_internal_demo` coordinated the genuine inventory mission. A `chief_of_staff` work order executed as `factory-chief-of-staff` and completed. Deploy and merge decisions stayed unauthorized. |
| Tax AI | tested | Synthetic fixtures only. Federal calculations matched independent tax-table checks. Transmission stayed off. Real taxpayer collection and filing remain blocked. Minnesota foundation amounts are not filing-ready. |
| Health ISF Enterprise Dashboard | completed | Branch dashboard groups Revenue, Enterprise Management, Software and Engineering, and Financial Intelligence. Local Workspace stayed locked without a session, so the headings were not viewed in the browser. Production dashboard remains on the previously deployed commit. |
| Growth pilot Enterprise readback | tested | Local Growth pilot rendered the four divisions and kept the MoneyMaker readback. Central dashboard auth was unavailable locally because the enterprise service token was not bound. Growth production origin was not modified. |
| AMICOR Health | deployed | Canonical production origin remained on `a27616fd693994a170551c2ceda74f813202c142`. This review did not redeploy or retest the Health trip workflow. |
| AMICOR Delivery | deployed | Frozen Delivery paths were not modified on this branch. Production origin commit was unchanged. This review did not retest Delivery operations. |
| Nova Core V1 | deployed | Frozen Nova Core paths were not modified on this branch. Production origin commit was unchanged. This review did not retest Nova Core surfaces. |
| Nova Freight V1 | deployed | Frozen Freight paths were not modified on this branch. Production origin commit was unchanged. This review did not retest Freight. |
| Nova Growth Agent | deployed | Public catalog lists Growth as commercially available. Python Growth origin remained on `90c75a4251867cc9ca4dd61118e43c04782bd5ca`. This branch's Growth dashboard edits are not deployed there. |
| Work & Revenue | pending | Present on the production service from the existing commit. This review did not retest Work & Revenue. |
| Nova Operations Agent | pending | Present in the commercial catalog and factory inventory. This review did not retest Operations checkout or fulfillment beyond MoneyMaker reuse. |
| Nova Creative Studio | pending | Factory inventory still lists Creative Studio. This review did not retest Creative Studio. Python origin restoration branch was left unchanged. |
| Nova Casting & Auditions | pending | Public catalog status remains sandbox preview. This review did not retest Casting. |
| Ask Nova | pending | Public catalog requires account access. This review did not retest Ask Nova. |
| Nova Snap | pending | Public catalog says calling is not live. This review did not retest Snap. |
| Nova Today | pending | Public catalog lists early access. This review did not retest Nova Today. |
| VoiceLedger Pro | pending | Tax AI inventory confirmed the product page, local ledger notes, and no e-file capability. Hosted preview was not retested in this review. Live sales stay disabled. |
| CFSS Budget Co-Pilot | pending | Public catalog says fictional-data preview and independent program review pending. This review did not retest it. |
| Receptionist | pending | Receptionist restoration stays a separate workstream and was not changed. |
| Communications | pending | Existing Communications surfaces were not modified or retested in this review. |
| Payments Connect | blocked | Connect webhook secret remains `STRIPE_WEBHOOK_SECRET`. LIVE charges stay unauthorized. No credential rotation was performed. |
| Lifesaver AI Care Cloud | pending | Public catalog lists in development. This review did not start or retest it. |
| Home Hub | pending | Public catalog lists future hardware, not for sale. No hardware validation was performed. |
| AMICOR Farm App | pending | Public catalog lists a concept. This review did not start it. |
| AMICOR corporate website | deployed | Public site remains the existing information site. Commercial marketing pages from PR #721 are on the integration branch and are not a production publish authorization. |

## Gates

No product in this registry was merged, deployed, charged live, or given real taxpayer data during this review.
