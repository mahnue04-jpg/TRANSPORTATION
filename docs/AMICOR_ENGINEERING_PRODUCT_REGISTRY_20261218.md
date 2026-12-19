# AMICOR engineering product registry — 19 December 2026

Prepared for Saye and Sherita. This registry reconciles the 18 December acceptance record with the independent review of `#724` at `a00ada797ea4f8d761b5602eaa29101c6100b7f3`. It records observed status only. It does not assign completion percentages.

Status labels: `completed`, `deployed`, `tested`, `blocked`, `pending`.

- `deployed` means the product is on a currently running production origin.
- `tested` means this review ran checks or genuine execution for that product.
- `completed` means the requested development slice is finished on the integration branch and is not a production claim.
- `blocked` means an owner decision or missing authorization stops the next step.
- `pending` means the remaining work was not finished or not re-verified.

When a product is both deployed and tested, the table uses `deployed` and the evidence says what was tested. A branch correction that is not on production is not described as deployed.

## Checkpoints

- Canonical Health ISF: `https://amicor-health-isf.onrender.com` at `a27616fd693994a170551c2ceda74f813202c142` on `main`
- Growth Python origin: `https://amicor-health-isf-py.onrender.com` at `90c75a4251867cc9ca4dd61118e43c04782bd5ca` on `fix/creative-studio-restore-page-20261031`
- Published Growth pilot: `https://nova-growth-pilot.apps.grok.bot/`
- Reviewed code head: `a00ada797ea4f8d761b5602eaa29101c6100b7f3`
- Later purchased-offer correction: `e70b6e6a02defb4ba698ac8c7df3c03315fe2f1c`
- Documentation head whose checks were verified before this registry update: `199da2027e570c444eb3fc8368ec852e14d566b5`
- Pull request `#724`: open, mergeable, clean, not merged
- Independent rerun on that head: 108 pytest passed, 5 MoneyMaker unittest passed, 74 Growth tests passed

## Review products

| Product | Status | Evidence from this review |
| --- | --- | --- |
| Commercial Revenue | tested | Purchased-offer matching now resolves the stored offer record. A valid `mmo_` offer id fulfilled its own website assessment, and a spreadsheet request against that purchase was rejected. Production `/api/nova/commercial-revenue/status` returns 401. Not deployed. |
| MoneyMaker | deployed | Production MoneyMaker status returns 401 without a session. The production page still uses the legacy token reader. The branch page uses the Workspace session. Production webhook returns `webhook_not_configured`. Canonical financial intelligence reports actual revenue 0 cents. LIVE charges stay off. Branch webhook isolation was covered by the rerun suite. |
| Software Factory | tested | Branch owner page uses the Workspace session. Production factory status returns 404. Not deployed. |
| Chief of Staff | tested | Covered by the Software Factory tests on this branch. Merge and deploy stay unauthorized. Not a separate production service. |
| Tax AI | tested | Branch foundation tests passed, 4 of 4 in the GitHub Tax AI job. Production Tax AI status returns 404. Transmission stays blocked. Not deployed. |
| Health ISF Enterprise Dashboard | deployed | Canonical production remains on `a27616fd`. Unauthenticated dashboard returns 401. Authenticated production dashboard access was not completed. The existing controlled admin login was rejected, and no owner session was available. Branch dashboard changes are tested and not deployed. |
| Growth pilot Enterprise readback | blocked | Python-origin service token is configured, length 64, fingerprint `2a35e0522b99`. Python-origin self-check returned 200 and reported Growth connected. Canonical token is not configured. Published Growth dashboard returns 401 without identity. The ops echo reports `stripe_live_authorized` true, while the public page shows TEST mode and Stripe LIVE off, and the public footer still claims LIVE checkout authorization. Signed-in published Growth access was not completed. |
| AMICOR Health | deployed | Canonical origin commit unchanged. Trip workflow was not retested. |
| AMICOR Delivery | deployed | Frozen Delivery paths were not modified. Operations were not retested. |
| Nova Core V1 | deployed | Frozen Nova Core paths were not modified. Surfaces were not retested. |
| Nova Freight V1 | deployed | Frozen Freight paths were not modified. Freight was not retested. |
| Nova Growth Agent | deployed | Published pilot remains the existing Growth workspace. Python origin commit unchanged. Branch footer correction is not deployed. LIVE status is unresolved, as recorded under Growth readback. |
| Work & Revenue | pending | Not retested in this review. |
| Nova Operations Agent | pending | Not retested beyond the existing MoneyMaker fulfillment path in the branch suite. |
| Nova Creative Studio | pending | The Creative Studio internal-production test passed as part of the 108. Hosted Creative Studio tools were not retested. Python origin restoration branch was left unchanged. |
| Nova Casting & Auditions | pending | Not retested. |
| Ask Nova | pending | Not retested. |
| Nova Snap | pending | Not retested. |
| Nova Today | pending | Not retested. |
| VoiceLedger Pro | pending | Not retested. Live sales stay disabled. |
| CFSS Budget Co-Pilot | pending | Not retested. |
| Receptionist | blocked | This branch has no receptionist module. Production `/nova/receptionist` serves the Health workspace shell. Staging host `nova-receptionist-staging-h799` reported `receptionist-early` with `voice_ready` false. The restore branch was not merged. Live voice stayed off. |
| Communications | pending | Not modified or retested. |
| Payments Connect | blocked | Connect webhook secret remains `STRIPE_WEBHOOK_SECRET`. MoneyMaker must not use that secret. LIVE charges stay unauthorized. No credential rotation was performed. |
| Lifesaver AI Care Cloud | pending | Not started or retested. |
| Home Hub | pending | No hardware validation was performed. |
| AMICOR Farm App | pending | Not started. |
| AMICOR corporate website | deployed | `https://getamicor.com/` returned 403 from this environment, so live public copy was not re-read. Branch marketing copy is not a production publish. |

## Status changes from the 18 December registry

- MoneyMaker moves from `tested` to `deployed`, because the production MoneyMaker service is running. Branch session corrections remain undeployed.
- Health ISF Enterprise Dashboard moves from `tested` to `deployed`, because production is serving the current `main` dashboard. Authenticated production viewing remains unverified.
- Growth pilot Enterprise readback moves from `tested` to `blocked`, because the published LIVE indicators disagree and signed-in production Growth access was not completed. Python-origin service authentication itself succeeded.
- Commercial Revenue, Software Factory, Chief of Staff, and Tax AI remain `tested` and undeployed.
- Products previously marked `pending` or `deployed` without a retest keep those labels.
- Payments Connect remains `blocked`.

## Remaining blockers

- `#724` is not merged. The reviewed code head is not on either production origin.
- Authenticated production Enterprise and Growth owner views were not completed. The available controlled admin login was rejected. No password was reset.
- Published Growth LIVE wording, the unloaded public status line, and the Python-origin ops echo do not agree. The ops echo is the hosted Growth report of `NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED`.
- Canonical Growth service token is not configured. The Python origin token is configured. Growth defaults to the Python origin.
- Purchased-offer matching is corrected on the branch and still needs owner review of the corrected commit.
- Receptionist is absent from this branch and from Health ISF production. The existing staging runtime is not a verified connected agent.
- Production MoneyMaker webhook remains unbound. Current Stripe TEST inventory has no endpoint for `/api/nova/moneymaker/webhook`.
- `MONEYMAKER_STRIPE_TEST_API` remains false in `render.yaml`, so production payment mode stays simulated unless a LIVE key is present and separately authorized.
- No verified actual settlement exists. Actual revenue is 0.
- Bugbot did not complete on the reviewed head.
- The pull-request description is updated in this pass to the verified 187 result and the later offer-matching correction. GitHub job counts stay separate from 187.
- Published Growth ops echo still reports `stripe_live_authorized` true. The authoritative source is the hosted Growth value of `NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED`. The public page does not prove that flag is false.
- Stripe TEST inventory has a Growth webhook and no MoneyMaker webhook.
- Canonical Growth connectivity is not configured. Current verified Growth connectivity is the Python origin.
- Merge, deploy, webhook binding, token binding, LIVE charges, outreach, and tax transmission remain closed.

## Blocker resolution evidence

- Documentation commit `6ddfe86a` was reconfirmed: 18 check runs completed, none failed, combined status success. Bugbot did not complete.
- Documentation head `199da202` completed the same 18 checks with no failed check. `#724` was then open, mergeable, and clean. Base remained `a27616fd`.
- Offer-matching tests added after `a00ada79`: 20 passed locally. Commercial-revenue CI on `199da202`: 117 passed. MoneyMaker CI on that head: 5 unittest passed and 49 pytest passed. These counts are not added to the earlier 187.
- Python-origin ops echo refreshed to `2026-12-19T00:45:49.224984+00:00` and still reported `stripe_live_authorized` true. Canonical production and the Python origin commits were unchanged.
- Read-only seed status: 10 of 10 seed accounts present, admin active, runtime seed password set and not the weak default. Owner dashboard sign-in remains unverified.
- $49 offer `growth_website_audit_49` is prepared as the first commercial offering. Payments and customer contact were not started.

## Owner actions

1. Saye and Sherita independently review the code head and this registry.
2. Each owner signs in with an existing owner account and records the production dashboard and published Growth LIVE flag.
3. Separate approval is required before merge, canonical deploy, Growth pilot deploy, token binding, TEST webhook binding, TEST API enablement, LIVE charges, outreach, or tax transmission.
4. Do not claim a paying customer until a verified actual settlement exists.

## Gates

No product in this registry was merged, deployed, charged live, or given real taxpayer data during this review.
