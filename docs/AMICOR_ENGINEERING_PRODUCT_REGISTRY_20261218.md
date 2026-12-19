# AMICOR engineering product registry — 18 December 2026

Prepared for Saye and Sherita. This registry records observed status only. It does not assign completion percentages.

Status labels used here: `completed`, `deployed`, `tested`, `blocked`, `pending`.

- `deployed` means the product is on a currently running production origin.
- `tested` means this acceptance pass ran local checks or genuine execution for that product.
- `completed` means the requested development slice for this review is finished on the integration branch and is not a production claim.
- `blocked` means an owner decision or external authorization is required before the next step.
- `pending` means this review did not finish the product's remaining work, or did not re-verify it.

Production origins checked in this review:

- Canonical Health ISF: `https://amicor-health-isf.onrender.com` at `a27616fd693994a170551c2ceda74f813202c142` on `main`
- Growth Python origin: `https://amicor-health-isf-py.onrender.com` at `90c75a4251867cc9ca4dd61118e43c04782bd5ca` on `fix/creative-studio-restore-page-20261031`
- Published Growth pilot: `https://nova-growth-pilot.apps.grok.bot/`
- Integration branch `integration/amicor-consolidated-acceptance-20261218` is not deployed
- Reviewed starting head: `06398d03399be6530924cb5234edefff5d44b42c`
- Acceptance corrections commit: `8289f3d9efbcd4cac813888e63ae74149de4da89`
- Pull request `#724` remained open, mergeable, and unmerged

## Review products

| Product | Status | Evidence from this review |
| --- | --- | --- |
| Commercial Revenue | tested | All 31 PR #721 files are present. The PR #721 head is not an ancestor because later corrections changed Batch 2 payment, fulfillment, router, schema, dashboard, and owner-page files. The signed-in owner page returned HTTP 200. Payment mode stayed `SIMULATED`. Unpaid delivery was refused. Actual, TEST, and simulated revenue stayed 0. Automatic outreach was refused. Not deployed. |
| MoneyMaker | tested | Owner page uses the Workspace session. Identity alone returned 401. Dedicated webhook isolation passed locally. Unpaid order `mmord_f87c0f0a2e62` was refused for fulfillment. Reconciliation stayed true with 1 order and 0 payments. Production webhook still returns `webhook_not_configured`. LIVE charges stay blocked. |
| Software Factory | tested | PR #722 head is an ancestor. All 17 files are present. The owner page now uses the Workspace session and returned HTTP 200 when signed in. Internal demo completed builder, independent review, and testing, then held release. Deploy stayed unauthorized. Additional spend stayed 0. Not deployed. |
| Chief of Staff | tested | A `chief_of_staff` work order executed as `factory-chief-of-staff` and completed. `run_internal_demo` coordinated the genuine inventory mission and held release. Merge and deploy stayed unauthorized. |
| Tax AI | tested | Synthetic fixtures only. `SYN-TAXPAYER-001` federal tax 286300 cents. `SYN-TAXPAYER-002` federal tax 620300 cents. Transmission stayed off. `POST /api/nova/tax-ai/transmit` returned 403. Real taxpayer collection and filing remain blocked. |
| Health ISF Enterprise Dashboard | tested | Signed-in local admin loaded `/api/enterprise/dashboard` with Revenue, Enterprise Management, Software and Engineering, and Financial Intelligence. Commercial Revenue, MoneyMaker, Software Factory, Tax AI, Growth, and Operations strips were connected. LIVE settled stayed unavailable. Actual revenue stayed $0.00. Dispatcher could read the dashboard. Rider received 403. Production dashboard stayed 401 without a session. Production remains on `a27616fd`. |
| Growth pilot Enterprise readback | tested | Local Growth pilot rendered the four divisions. The footer now stays in TEST checkout while `stripe_live_authorized` is false. Central readback stayed `dashboard_http 401` because `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN` is missing. The published pilot still shows the old footer that says $49 / $99 pricing is authorized for LIVE checkout. Production Growth dashboard API returned 401 without identity. Authenticated production Growth access was not completed because no existing owner session was available and credentials were not reset. |
| AMICOR Health | deployed | Canonical production origin remained on `a27616fd693994a170551c2ceda74f813202c142`. This review did not redeploy or retest the Health trip workflow. |
| AMICOR Delivery | deployed | Frozen Delivery paths were not modified on this branch. Production origin commit was unchanged. This review did not retest Delivery operations. |
| Nova Core V1 | deployed | Frozen Nova Core paths were not modified on this branch. Production origin commit was unchanged. This review did not retest Nova Core surfaces. |
| Nova Freight V1 | deployed | Frozen Freight paths were not modified on this branch. Production origin commit was unchanged. This review did not retest Freight. |
| Nova Growth Agent | deployed | Published pilot remains the existing Growth workspace. Python Growth origin remained on `90c75a4251867cc9ca4dd61118e43c04782bd5ca`. Branch Growth footer and website wording corrections are not deployed. |
| Work & Revenue | pending | Present on the production service from the existing commit. This review did not retest Work & Revenue. |
| Nova Operations Agent | pending | Present in the commercial catalog and factory inventory. This review did not retest Operations checkout or fulfillment beyond MoneyMaker reuse. |
| Nova Creative Studio | pending | Factory inventory still lists Creative Studio. The signed-in Health dashboard showed the Creative Studio strip as connected and prepare-only. This review did not retest Creative Studio media tools. Python origin restoration branch was left unchanged. |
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
| AMICOR corporate website | deployed | Public site remains the existing information site. `https://getamicor.com/` returned 403 from this environment, so live public copy was not re-read. Branch marketing pages now say Stripe LIVE stays off until owner authorization. That copy is not a production publish authorization. |

## Remaining blockers

- PR #724 is not merged.
- The integration branch is not deployed.
- Production MoneyMaker webhook remains unbound and returns `webhook_not_configured`.
- Stripe LIVE charges remain unauthorized. No verified actual settlement exists. Actual revenue is 0.
- Published Growth pilot still claims $49 / $99 LIVE checkout authorization while also showing TEST mode and Stripe LIVE off.
- Local Growth-to-Enterprise readback cannot authenticate because the enterprise service token is unbound.
- Authenticated production Enterprise dashboard and authenticated production Growth dashboard were not viewed. No credentials were created or reset.
- Automatic outreach, tax transmission, merge, deploy, webhook binding, and LIVE activation remain closed.

## Owner actions

1. Saye and Sherita independently review this integration branch and the acceptance report.
2. Separate approval is required before merge into `main`.
3. Separate approval is required before any production deploy of the canonical Health ISF service.
4. Separate approval is required before a Growth pilot deploy that would publish the corrected footer.
5. Bind the existing TEST MoneyMaker webhook secret name without rotating credentials.
6. Bind the existing Growth enterprise service token if authenticated Growth-to-Enterprise readback is required.
7. Keep LIVE charge flags, automatic outreach, and tax transmission off until separately authorized.
8. Do not claim a paying customer until a verified actual settlement exists.

## Gates

No product in this registry was merged, deployed, charged live, or given real taxpayer data during this review.
