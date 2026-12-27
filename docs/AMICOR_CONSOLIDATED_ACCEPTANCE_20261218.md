# AMICOR final independent acceptance — 19 December 2026

Prepared for Saye and Sherita. This record covers pull request `#724` on `integration/amicor-consolidated-acceptance-20261218`. It is not merge authorization, deploy authorization, webhook-binding authorization, token-binding authorization, LIVE-charge authorization, outreach authorization, or tax-transmission authorization.

The code review below is of verified head `a00ada797ea4f8d761b5602eaa29101c6100b7f3`. A later documentation commit on the same branch records this review. That documentation commit does not change product code. Owners who accept these records must name the head they approve.

## Decision

Purchased-offer matching is corrected after the `a00ada79` review. Merge, deploy, webhook binding, Growth token binding, LIVE charges, outreach, and tax transmission stay closed until Saye and Sherita approve the corrected commit.

AMICOR's first legitimate customer revenue remains blocked. There is no verified actual settlement. Canonical production reports MoneyMaker actual revenue of 0 cents. TEST and simulated payments are not legitimate customer revenue. The production MoneyMaker webhook returns `webhook_not_configured`. MoneyMaker LIVE flags in `render.yaml` remain false. Authenticated production owner views were not completed.

## Purchased-offer correction

Correction commit: `e70b6e6a02defb4ba698ac8c7df3c03315fe2f1c`. The earlier review of `a00ada797ea4f8d761b5602eaa29101c6100b7f3` found that any stored MoneyMaker offer row received the website-assessment aliases, and that a real `mmo_` offer id could not fulfill its own deliverable.

Fulfillment now resolves the purchased service from the order and the stored offer record. The broad website alias fallback is removed. A valid `mmo_` id fulfills its own purchased deliverable. Website, spreadsheet, workflow, and research aliases are accepted only for that same service. Cross-service requests return `offer_mismatch`. Unknown mappings return `offer_unmapped`. Conflicting mappings return `offer_ambiguous`. Rejected attempts create no delivery record and do not change actual revenue or net.

Local signed-in check: MoneyMaker offer `mmo_c7fa3a6d0dab` delivered `website_assessment` as `simulated_delivery`. A spreadsheet request against that order returned `offer_mismatch`. Simulated revenue was 2900 cents. Actual revenue stayed 0. Net stayed 0.

Regression after this correction: 136 passed across offer matching, commercial revenue, MoneyMaker, owner session, consolidated acceptance, Software Factory, Tax AI, enterprise financial intelligence, Growth S2S, and Health ISF enterprise security. Baseline failures remain separate: dispatcher ride assignment, Nova Core `/api/nova/ask`, and workspace Health navigation. The seeded admin `/me` check passed in the isolated run.

Receptionist remains absent on this branch and on `main`. The existing restore work is on `origin/cursor/receptionist-restore-b793` and was not merged. Production `/nova/receptionist` serves the Health workspace shell. Staging host `nova-receptionist-staging-h799` reported `receptionist-early` with `voice_ready` false. The seven-agent board still reports receptionist absent and connected count 0.

The branch Growth footer still keeps $49 / $99 offers in TEST checkout while Stripe LIVE is unauthorized. That disclosure stays required for any later authorized Growth release. The published pilot was not redeployed.

## Branch and production checkpoints

- Integration branch: `integration/amicor-consolidated-acceptance-20261218`
- Pull request: `#724`, open, mergeable, mergeable state `clean`, not merged
- Reviewed code head: `a00ada797ea4f8d761b5602eaa29101c6100b7f3`
- Base on `main`: `a27616fd693994a170551c2ceda74f813202c142`
- Commits ahead of `main`: 13
- Files changed versus `main`: 77
- GitHub reports the branch is not rebaseable. A later authorized merge should use a merge commit unless the owners choose another method that GitHub accepts at that time.
- Canonical production: `https://amicor-health-isf.onrender.com` at `a27616fd693994a170551c2ceda74f813202c142` on `main`
- Growth Python origin: `https://amicor-health-isf-py.onrender.com` at `90c75a4251867cc9ca4dd61118e43c04782bd5ca` on `fix/creative-studio-restore-page-20261031`
- Published Growth pilot: `https://nova-growth-pilot.apps.grok.bot/`
- Current canonical rollback target, unless production moves: `a27616fd693994a170551c2ceda74f813202c142`

Frozen Delivery, Nova Core, Nova Freight, and Receptionist path names are absent from the branch diff versus `main`. The Health ISF route change on this branch adds Enterprise dashboard fields. MoneyMaker, Commercial Revenue, Software Factory, and Tax AI routers are each mounted once.

## Independent test verification

The reported 187 passing tests were rerun on `a00ada797ea4f8d761b5602eaa29101c6100b7f3`.

- Consolidated pytest suite: 108 passed. The suite is the commercial, MoneyMaker, owner-session, consolidated-acceptance, enterprise financial-intelligence, Growth S2S, Software Factory, Tax AI, and Creative Studio internal-production files named in the prior acceptance record. The same commercial, factory, and Tax AI files without the Creative Studio internal-production test collect 107 tests.
- MoneyMaker pilot unittest, run from the repository root: 5 passed.
- Growth pilot `npm test`: 74 passed, 0 failed.
- `node --check` passed for `health-isf.js`, `nova-owner-session.js`, and `sessionManager.js`.

108 + 5 + 74 = 187.

GitHub checks on `a00ada797ea4f8d761b5602eaa29101c6100b7f3` completed with no failed check. Combined commit status was success. Successful checks: Cloudflare Pages, software-factory, work-and-revenue, qualification, casting-db-integration, build, country-eligibility, moneymaker, package, preview-regressions, tax-ai-foundation, commercial-revenue, qualification-regression, backend-diagnostic, and Header rules. Neutral checks: Cursor Bugbot, Redirect rules, and Pages changed. The Bugbot check summary says the Bugbot run failed to run. The pull-request comment says Bugbot hit a usage limit. That neutral result is not a completed Bugbot review.

GitHub job logs confirm these subsets, which overlap and are not a second copy of the 187:

- commercial-revenue: 97 passed
- moneymaker: MoneyMaker unittest 5 passed, plus 49 pytest passed
- software-factory: 6 passed
- tax-ai-foundation: 4 passed

The 187 result belongs to `a00ada797ea4f8d761b5602eaa29101c6100b7f3`. Later GitHub job counts overlap that suite and are not added to 187.

## Production access

No production owner session was present in the available browser profiles. The only host cookie found was a local `127.0.0.1` admin session. Process environment did not contain a Growth service token, a MoneyMaker webhook secret, or an owner access token.

One login was attempted on canonical production with the existing controlled admin account already configured for this service. The response was 401, invalid email or password. No password was reset, and no other account was tried. MoneyMaker, Commercial Revenue, Software Factory, and Tax AI owner routes also require an email already present on the operator grant list or in `NOVA_V3_OWNER_EMAILS`. The controlled admin account is not that owner grant.

Unauthenticated canonical results at this review:

- `/api/enterprise/dashboard`: 401
- `/api/nova/moneymaker/status`: 401
- `/api/nova/commercial-revenue/status`: 401
- `/api/nova/commercial-revenue/payment-readiness`: 404, because this branch is not deployed
- `/api/nova/software-factory/status`: 404
- `/api/nova/tax-ai/status`: 404
- `POST /api/nova/moneymaker/webhook`: `webhook_not_configured`
- `/nova/moneymaker` and `/nova/commercial-revenue`: HTTP 200, still using the legacy `amicor_token` reader
- `/nova/software-factory` and `/nova/tax-ai`: HTTP 200 workspace shell, without the branch owner pages

Published Growth `/api/version` and `/api/dashboard` returned 401 without identity. Authenticated production Enterprise and Growth owner views remain unverified.

Service-to-service access on the Python origin was verified without exposing a token. `GET /api/enterprise/nova-growth/self-check` returned 200, `ok: true`, organization resolved to `AMICOR-DEFAULT`, and `nova_growth_connected: true`. Canonical auth metadata reports the Growth service token is not configured.

## Growth LIVE status

These observations disagree. None of them is a verified LIVE settlement.

- Published page badge: `Supervised customer pilot · TEST mode · no live charges`
- Published page text: Stripe LIVE stays gated until authorization
- Published footer: `Commercial $49 / $99 pricing is authorized for LIVE checkout when safeguards pass.`
- Published server-rendered status line: `Stripe LIVE off`
- Python-origin auth metadata top level: `stripe_live_authorized` false
- Python-origin ops echo received `2026-12-19T00:15:50.675457+00:00`: `stripe_live_authorized` true, automatic outreach false, deploy sha `b78a49cff5ed`, genuine prospects 8, follow-ups queued 8, autonomous runs 200
- Python-origin self-check copies that echo into `nova_growth.stripe_live_authorized: true`
- Local Growth on the same deploy sha reports `stripe_live_authorized` false and could not post an ops report because the local service token is missing

Health ISF policy says Growth Stripe LIVE is gated by the Growth app secret and that Enterprise only echoes the ops snapshot. The echo is therefore a report from a token-holding Growth process. The published pilot is the remaining known Growth runtime that can reach the Python origin. The signed-in published dashboard was not opened, so the current published `stripe_live_authorized` value was not read directly.

The branch footer follows `stripe_live_authorized`. The published pilot was not redeployed.

Canonical financial intelligence reports LIVE settled revenue unavailable, MoneyMaker actual revenue 0 cents, and no Growth ops report. `https://getamicor.com/` returned 403 from this environment.

## Merge procedure

Do not merge until Saye and Sherita each record approval of the exact head.

1. Confirm `#724` is still open and the head is the commit both owners approved.
2. Confirm `main` is still `a27616fd693994a170551c2ceda74f813202c142`, or stop and re-review if `main` has moved.
3. Confirm required checks on the approved head are complete and that no check has failed.
4. Merge with a merge commit. Do not squash or rebase unless both owners separately approve that method. GitHub currently reports this branch is not rebaseable.
5. Record the resulting `main` commit.
6. Do not deploy in the same approval as the merge.

## Deployment procedure

Do not deploy until both owners separately approve one production deploy of the merged commit.

1. Deploy only the existing Render service `amicor-health-isf`. Root directory `backend`. Health check `/api/health/readiness`.
2. Do not deploy, rename, or restart `amicor-health-isf-py`.
3. Do not deploy the published Growth pilot in this step.
4. Leave `MONEYMAKER_STRIPE_LIVE_AUTHORIZED`, `MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED`, and `MONEYMAKER_STRIPE_TEST_API` false.
5. Do not bind or rotate secrets during the deploy.
6. Wait until `/api/health/live` reports the merged commit and `/api/health/readiness` reports ready.
7. If the health check fails, start the rollback procedure. Do not retry by changing secrets or LIVE flags.

## Rollback procedure

1. Keep LIVE flags, automatic outreach, and tax transmission off.
2. Roll only `amicor-health-isf` back to the last owner-verified canonical commit. At this review that commit is `a27616fd693994a170551c2ceda74f813202c142`, unless production has since moved under a separate authorization.
3. Do not roll back, deploy, or rename `amicor-health-isf-py`.
4. Do not rotate secrets.
5. Confirm `/api/health/live` again reports the rollback commit.
6. Confirm unauthenticated enterprise, MoneyMaker, and commercial status routes still require authentication, and that the MoneyMaker webhook state matches the pre-deploy state.

## Post-deployment verification

Run these only after an authorized deploy. Stop and roll back if a required check fails.

1. `/api/health/live` reports the approved merged commit on `main`.
2. `/api/health/readiness` reports ready.
3. Python origin `/api/health/live` still reports `90c75a4251867cc9ca4dd61118e43c04782bd5ca`.
4. Unauthenticated `/api/enterprise/dashboard`, MoneyMaker status, and commercial status return 401.
5. Signed-in owner pages for MoneyMaker, Commercial Revenue, and Software Factory read the Workspace session and do not read `amicor_token`.
6. An identity record alone still returns 401.
7. Signed-in owner APIs for commercial status, payment readiness, reconciliation, MoneyMaker status, factory status, and Tax AI foundation return 200.
8. Payment readiness reports the secret value is not returned. LIVE charges remain false.
9. `POST /api/nova/moneymaker/webhook` still returns `webhook_not_configured` until a separate webhook-binding approval is executed.
10. Tax AI transmit remains refused.
11. Canonical auth metadata still reports Growth LIVE grants false and automatic outreach false.
12. No TEST or simulated payment is recorded as actual revenue.

## Growth service-token binding procedure

Do not rotate the existing token. Do not paste the token into chat, tickets, or this repository. Compare only length and the non-reversible fingerprint.

Current observed state:

- Python origin `https://amicor-health-isf-py.onrender.com`: configured, length 64, fingerprint `2a35e0522b99`, normalize status ok. Self-check succeeded.
- Canonical origin `https://amicor-health-isf.onrender.com`: not configured, length 0, fingerprint empty.
- Growth default enterprise base: `NOVA_ENTERPRISE_API_BASE`, otherwise the Python origin.
- Header: `X-Amicor-Nova-Growth-Service-Token`
- Growth secret names: `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN`, then `NOVA_ENTERPRISE_SERVICE_TOKEN`
- Published Growth already posts an ops report to the Python origin. Local Growth is missing the pilot token.

Binding steps, only after separate owner approval:

1. Decide which Enterprise origin Growth should call. The current Growth default is the Python origin, which already has the token configured. Binding the canonical origin does not change Growth readback unless `NOVA_ENTERPRISE_API_BASE` is also pointed at the canonical origin.
2. If the Python origin remains the Growth target, leave the existing Render value on `amicor-health-isf-py` unchanged. Confirm metadata still shows length 64 and fingerprint `2a35e0522b99`.
3. On the Growth process that is missing the token, bind the existing value to `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN`. Do not create a new token.
4. If the owners instead require Growth to call the canonical origin, bind that same existing value to the canonical service secret name, then set the Growth base to the canonical origin. Do not leave Growth pointed at one origin while the token is bound only on the other.
5. Restart only the process whose secret binding changed.
6. Confirm the target origin metadata fingerprint matches `2a35e0522b99` and length 64. If the fingerprint differs, stop. Do not rotate either side.
7. Confirm Growth readback shows the fingerprint match and a dashboard HTTP 200. Confirm the token value is absent from the response.
8. Confirm Enterprise still reports that it does not grant Stripe LIVE or automatic outreach.

## MoneyMaker TEST webhook and settlement procedure

Do not bind the webhook until both owners separately approve TEST webhook configuration. Do not use a LIVE Stripe endpoint for this procedure.

Current production result: `POST /api/nova/moneymaker/webhook` returns `webhook_not_configured`. MoneyMaker verifies only `STRIPE_MONEYMAKER_WEBHOOK_SECRET`. `STRIPE_WEBHOOK_SECRET` is the Connect secret and must not authenticate MoneyMaker events.

Configuration steps, only after separate approval:

1. In Stripe TEST mode, create one webhook endpoint for `https://amicor-health-isf.onrender.com/api/nova/moneymaker/webhook`.
2. Subscribe only to `checkout.session.completed`, `checkout.session.async_payment_succeeded`, and `charge.refunded`.
3. Store the signing secret only in the existing `STRIPE_MONEYMAKER_WEBHOOK_SECRET` binding. Do not copy it into `STRIPE_WEBHOOK_SECRET`. Do not rotate either secret.
4. Keep `MONEYMAKER_STRIPE_LIVE_AUTHORIZED` and `MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED` false.
5. TEST API checkout also requires the existing TEST secret key and `MONEYMAKER_STRIPE_TEST_API`. Leave that flag false until the owners separately approve TEST API use. While it is false, payment mode stays `SIMULATED` unless a LIVE key is present.
6. Signed-in owner readiness is `GET /api/nova/commercial-revenue/payment-readiness`. That route exists on this branch and returns 404 on current production. The response must not contain the secret.
7. Send one Stripe TEST event. A valid dedicated-secret signature must be accepted. A Connect-secret signature must be rejected as `invalid_signature`. An unsigned or empty-secret request must fail.
8. A TEST `checkout.session.completed` event may settle only a bound MoneyMaker order. An unbound session returns `unknown_session`. A repeated event id returns the stored duplicate result.
9. Confirm the settled TEST payment is recorded in the TEST lane. Confirm ACTUAL revenue is unchanged. Confirm `livemode` true is refused while `MONEYMAKER_STRIPE_LIVE_AUTHORIZED` is false.
10. Confirm fulfillment still refuses an unpaid order, a refunded order, and an offer that does not match the purchased service. A valid `mmo_` offer id must fulfill its own purchased deliverable.
11. A TEST settlement is not legitimate customer revenue.

## Shortest verified commercial path

The shortest existing customer offer is the published Growth website audit at $49, offer `growth_website_audit_49`. That offer is already on the published Growth pilot, and the pilot already reports to the Python origin. The $99 monthly marketing offer is on the same pilot and is a subscription, so it is not the first one-time settlement.

The MoneyMaker $29 website inspection is on canonical production, but settlement verification is blocked while the dedicated webhook is unbound and `MONEYMAKER_STRIPE_TEST_API` is false. Commercial Revenue catalog pages from this branch are not on production.

The Growth path still cannot produce legitimate revenue today:

1. The published footer still claims LIVE checkout authorization.
2. The ops echo and the public TEST wording disagree, and the signed-in published LIVE flag was not read.
3. Automatic outreach is off. A customer conversation requires a separate owner-approved contact. This review did not contact anyone.
4. LIVE checkout requires separate owner authorization and genuine customer consent.
5. A TEST or simulated checkout does not count.
6. Revenue is recorded only after a verified actual settlement in the ACTUAL lane.

No first customer revenue was created in this review.

## Joint acceptance checklist

Saye and Sherita each complete this checklist independently. A checked item is an observation, not an authorization.

- [ ] Reviewed the purchased-offer correction commit and any later documentation commit named in the approval. The prior reviewed code head was `a00ada797ea4f8d761b5602eaa29101c6100b7f3`.
- [ ] Confirmed `#724` is open, unmerged, and based on `main` at `a27616fd693994a170551c2ceda74f813202c142`.
- [ ] Confirmed the independent rerun: 108 pytest, 5 MoneyMaker unittest, 74 Growth, total 187.
- [ ] Confirmed GitHub checks on the reviewed head completed with no failed check, and noted that Bugbot did not complete.
- [ ] Confirmed canonical production remains `a27616fd693994a170551c2ceda74f813202c142` and the Python origin remains `90c75a4251867cc9ca4dd61118e43c04782bd5ca`.
- [ ] Signed in with an existing owner account and viewed the canonical Enterprise dashboard. This review could not complete that step.
- [ ] Signed in to the published Growth pilot and recorded the dashboard `stripe_live_authorized` value. This review could not complete that step.
- [ ] Confirmed the published Growth footer wording against the signed-in LIVE flag.
- [ ] Confirmed MoneyMaker production webhook remains `webhook_not_configured` until a separate binding approval.
- [ ] Confirmed canonical Growth token metadata remains unconfigured, and Python-origin fingerprint remains `2a35e0522b99` with length 64, unless a later approved binding changes that.
- [ ] Confirmed actual revenue remains 0 and that no TEST payment is described as customer revenue.
- [ ] Recorded separate decisions, each yes or no: merge, canonical deploy, Growth pilot deploy, Growth token binding, MoneyMaker TEST webhook binding, TEST API enablement, LIVE charges, customer outreach, and tax transmission.

## Owner approvals required

None of these approvals is granted by this document. Each one needs a separate recorded approval from both Saye and Sherita.

1. Acceptance of the reviewed code head, and of any later documentation commit if that commit is included.
2. Merge of the approved head into `main`.
3. One production deploy of the merged commit to `amicor-health-isf`.
4. Rollback, if that deploy fails post-deployment verification.
5. Growth pilot deploy, if the owners want the corrected footer published.
6. Growth service-token binding, using the existing token only.
7. MoneyMaker TEST webhook binding, using the existing secret name only.
8. `MONEYMAKER_STRIPE_TEST_API` enablement, if TEST Stripe checkout is required.
9. Any LIVE flag and any first LIVE customer charge.
10. Any customer outreach.
11. Any tax transmission.
12. Any credential rotation or password reset, which this review does not request.

## Gates that remain closed

- Merge to `main`
- Production deploy
- Growth pilot deploy
- Growth service-token binding
- MoneyMaker TEST webhook binding
- Stripe LIVE charges
- Automatic outreach
- Credential rotation and password reset
- Tax transmission
- Additional spending

Product status is reconciled in `docs/AMICOR_ENGINEERING_PRODUCT_REGISTRY_20261218.md`.

## Blocker resolution pass — 19 December 2026

This pass started from documentation commit `6ddfe86a5468e47549ef7aad62895fab75b5c036`. The branch had already moved to `18a812c1beb391d42c3c75018b5f3df021142dff` because purchased-offer correction `e70b6e6a02defb4ba698ac8c7df3c03315fe2f1c` landed after that documentation commit. The 187-test rerun was not repeated. Product code changed after `a00ada79`, so the new offer-matching file was run: 20 passed. GitHub commercial-revenue on `18a812c1` reported 117 passed, which is the prior commercial job plus those 20 tests. That 117 is not added to 187.

### Checks and mergeability

On `6ddfe86a5468e47549ef7aad62895fab75b5c036`, all 18 check runs completed. No check failed. Combined status was success. Cursor Bugbot was neutral and reported that the Bugbot run failed.

On `18a812c1beb391d42c3c75018b5f3df021142dff`, all 18 check runs completed. No check failed. Combined status was success. Pull request `#724` was open, mergeable, mergeable state `clean`, and not rebaseable. Base remained `a27616fd693994a170551c2ceda74f813202c142`. Bugbot again reported that the run failed. There are no pull-request reviews.

### Manual code review

Bugbot did not review the branch, so this pass reviewed the payment, session, fulfillment, and LIVE gates directly.

- MoneyMaker verifies only `STRIPE_MONEYMAKER_WEBHOOK_SECRET`. A LIVE event is refused while `MONEYMAKER_STRIPE_LIVE_AUTHORIZED` is off.
- Branch MoneyMaker, Commercial Revenue, and Software Factory pages read `AmiCorOwnerSession`.
- Tax AI transmission remains blocked with `foundation_blocks_transmission`.
- `render.yaml` keeps MoneyMaker LIVE authorization, LIVE charges, and TEST API false.
- Frozen Delivery, Freight, Nova Core, and Receptionist path names are absent from the branch diff versus `main`.
- Purchased-offer fulfillment now resolves one service from the stored offer. Cross-service, unknown, ambiguous, unpaid, and refunded requests fail closed. The 20 offer-matching tests passed.
- Residual review note: an older MoneyMaker draft with no catalog key can still map to the website inspection when the stored subject contains `website inspection` and the price matches. New offers store `catalog_offer_id`. This note is not a production deploy finding.

No review finding in this pass requires a product-code change before owner review. Merge and deploy stay closed.

### Production owner authentication

Read-only diagnostics only. No login retry, password reset, or credential change.

- `GET /api/auth/deployment/seed-status` returned 200. Expected accounts 10, present 10, missing 0. The admin seed account is present and active. Six seed accounts are active and allowed for ops. Four are inactive.
- The runtime seed password is set and is not the weak default. Deployment sync is not configured.
- `GET /api/auth/me` and `GET /api/auth/session` returned 401 without a session.
- The earlier controlled admin login was rejected. That result matches a runtime seed password that is no longer the historical default.
- Seed status does not report the operator owner-grant account. Authenticated owner dashboard access remains unverified.
- Canonical production remains `a27616fd693994a170551c2ceda74f813202c142`. The Python origin remains `90c75a4251867cc9ca4dd61118e43c04782bd5ca`.

### Growth LIVE source

The authoritative Growth flag is the hosted Growth process value of `NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED`. `liveBillingAuthorized()` reads only that name. The dashboard, version route, and ops-report payload all use that function. Enterprise copies the newest ops report. Enterprise does not grant LIVE.

Verified indicators:

- Python-origin ops echo received `2026-12-19T00:30:49.214378+00:00` still reports `stripe_live_authorized` true, deploy sha `b78a49cff5ed`, automatic outreach false.
- The hosted cron path pushes that ops report. Local Growth on the same sha reports `stripe_live_authorized` false and cannot post, because the local service token is missing.
- Published `/api/version` and `/api/dashboard` return 401 without identity, so the signed-in server flag was not read directly.
- The published page bundle hardcodes `Commercial $49 / $99 pricing is authorized for LIVE checkout when safeguards pass.` The branch correction is not in that bundle.
- The published status line shows `Stripe LIVE off` when the dashboard has not loaded. An unauthenticated page therefore does not prove the server flag is false.
- `runUnattendedCommerceMaintenance()` returns `stripe_live_authorized: false` even though the ops payload uses `liveBillingAuthorized()`. That return value is not the Enterprise echo.

The conflicting public TEST wording is a display and deploy gap. The current hosted Growth report says the LIVE authorization flag is true. That flag is not a verified LIVE settlement. Owners must confirm whether `NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED` is intentionally set on the published Growth app. This pass did not change that secret.

### Canonical Growth connectivity

Current verified Growth connectivity is the Python origin, not the canonical origin.

- Growth default base is `https://amicor-health-isf-py.onrender.com` unless `NOVA_ENTERPRISE_API_BASE` or `NOVA_GROWTH_ENTERPRISE_API_BASE` is set.
- Python origin token is configured, length 64, fingerprint `2a35e0522b99`. Self-check previously returned 200. A fresh ops echo is present.
- Canonical token is not configured. Canonical env key is absent. Canonical ops echo is absent.

Canonical connectivity requires all of the following, and none was performed:

1. Bind the existing token on `amicor-health-isf` as `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN`. Do not rotate it.
2. Confirm canonical metadata shows configured, length 64, fingerprint `2a35e0522b99`.
3. Set the Growth enterprise base to `https://amicor-health-isf.onrender.com`.
4. Keep the same existing token on the Growth app.
5. Confirm Growth readback HTTP 200 and confirm Enterprise still grants neither LIVE nor automatic outreach.

Binding the canonical token without pointing Growth at the canonical origin does not change current Growth readback.

### MoneyMaker TEST webhook requirements

Stripe TEST account `Amicor Nova` was listed read-only. Eight TEST webhook endpoints exist. One enabled endpoint is the Growth pilot URL `https://nova-growth-pilot.apps.grok.bot/api/checkout/webhook`, subscribed to `checkout.session.completed` and `checkout.session.async_payment_succeeded`. No TEST endpoint uses `https://amicor-health-isf.onrender.com/api/nova/moneymaker/webhook`. Production MoneyMaker webhook still returns `webhook_not_configured`.

A later approved MoneyMaker TEST binding requires:

1. A new Stripe TEST endpoint for `https://amicor-health-isf.onrender.com/api/nova/moneymaker/webhook`.
2. Events `checkout.session.completed`, `checkout.session.async_payment_succeeded`, and `charge.refunded`.
3. The signing secret stored only as `STRIPE_MONEYMAKER_WEBHOOK_SECRET`.
4. `STRIPE_WEBHOOK_SECRET` left as the Connect secret.
5. The existing Growth TEST webhook left unchanged.
6. LIVE flags left false.
7. `MONEYMAKER_STRIPE_TEST_API` left false until a separate approval.
8. A TEST settlement kept out of actual revenue.

No webhook was created or changed.

### $49 Growth website audit

Prepared offer, not activated:

- Offer id: `growth_website_audit_49`
- Price: 4900 cents, one-time
- Customer path: signed-in published Growth workspace at `https://nova-growth-pilot.apps.grok.bot/`
- Existing TEST price label: Nova Growth website audit (TEST $49)
- Existing LIVE price and product ids are already defined in the Growth catalog and must not be recreated
- LIVE checkout also requires `NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED` and a LIVE secret. LIVE checkout enables automatic tax. That is not Tax AI transmission.
- The existing Growth TEST webhook can verify a TEST payment only. A TEST payment is not legitimate customer revenue.
- The $99 monthly offer stays out of the first one-time settlement.

No checkout was opened. No customer was contacted. No payment was activated.

Before any first legitimate $49 settlement, Saye and Sherita still need to confirm the published LIVE flag, correct the published footer through a separately approved Growth deploy, approve any customer contact, authorize LIVE checkout, and verify an actual settlement.

### Joint owner acceptance package

Saye and Sherita each record the same observations. A signature on an observation is not an approval to merge, deploy, bind, charge, contact a customer, or transmit tax.

- [ ] Current review head named in the approval, including documentation head `199da202` and any later documentation commit.
- [ ] `#724` open, unmerged, mergeable, clean, base `a27616fd`.
- [ ] Checks on the approved head completed with no failed check. Bugbot did not complete.
- [ ] 187 remains the `a00ada79` result: 108 pytest, 5 MoneyMaker unittest, 74 Growth. Later CI counts are not added to 187.
- [ ] Offer-matching correction reviewed. Local offer-matching run: 20 passed.
- [ ] Canonical production `a27616fd`. Python origin `90c75a42`.
- [ ] Owner sign-in to the canonical Enterprise dashboard. Not completed in this pass.
- [ ] Owner sign-in to published Growth `/api/version` and record `stripe_live_authorized`. Not completed in this pass.
- [ ] Confirm whether published `NOVA_GROWTH_STRIPE_LIVE_AUTHORIZED` is intentionally set, given the ops echo value true.
- [ ] Published footer still claims LIVE checkout authorization.
- [ ] Canonical Growth token still unconfigured. Python-origin fingerprint `2a35e0522b99`, length 64.
- [ ] MoneyMaker production webhook still `webhook_not_configured`. Stripe TEST inventory has no MoneyMaker endpoint.
- [ ] Growth TEST webhook remains the existing published Growth endpoint.
- [ ] Actual revenue remains 0.
- [ ] Separate yes or no for each action: merge, canonical deploy, Growth deploy, canonical token binding, MoneyMaker TEST webhook binding, TEST API enablement, Growth LIVE flag confirmation, LIVE charge, customer outreach, tax transmission.

### Controlled release sequence

Do not start the next step until both owners approve that step.

1. Owners accept the named head and complete the signed-in production and Growth checks.
2. Owners confirm the published Growth LIVE flag and decide whether it stays set.
3. Separate merge approval, using a merge commit.
4. Separate canonical deploy of `amicor-health-isf` only. Python origin stays unchanged.
5. Post-deployment verification, or rollback to `a27616fd` if production has not moved.
6. Separate Growth deploy if the corrected footer should be published.
7. Separate decision on canonical Growth token binding, only if Growth should read the canonical origin.
8. Separate MoneyMaker TEST webhook binding, if MoneyMaker TEST settlement is required. The $49 Growth path does not need that binding.
9. Separate LIVE authorization and a separately approved customer conversation before any first $49 LIVE checkout.
10. Record revenue only after a verified actual settlement.

Outreach, tax transmission, credential changes, and additional spending stay closed.

## Check verification — 19 December 2026, after documentation head `199da202`

This addendum records completed GitHub checks. It does not change product code. The 187-test suite was not rerun.

Named documentation commit `6ddfe86a5468e47549ef7aad62895fab75b5c036` was reconfirmed. All 18 check runs completed. 15 concluded success and 3 concluded neutral. No check failed. Combined status was success. Cursor Bugbot was neutral and reported that the run failed because a usage limit was reached.

Current documentation head `199da2027e570c444eb3fc8368ec852e14d566b5` completed the same way. All 18 check runs completed. 15 concluded success and 3 concluded neutral. No check failed. Combined status was success. The successful jobs include `backend-diagnostic`, `commercial-revenue`, `moneymaker`, `software-factory`, `tax-ai-foundation`, and `work-and-revenue`. Cursor Bugbot was neutral and reported that the run failed because a usage limit was reached. There are no pull-request reviews.

Pull request `#724` remained open and unmerged. After those checks finished, GitHub reported mergeable true, mergeable state `clean`, not rebaseable, and base `a27616fd693994a170551c2ceda74f813202c142`. The pull-request description already reports the verified 187 result as 108 pytest, 5 MoneyMaker unittest, and 74 Growth tests. It does not add overlapping CI counts to 187.

GitHub commercial-revenue on `199da202` reported 117 passed. GitHub MoneyMaker on the same head reported 5 unittest passed and 49 pytest passed. Those job counts overlap earlier suites and are not added to 187.

Read-only production checks after this verification:

- Canonical production remained `a27616fd693994a170551c2ceda74f813202c142` on `main`.
- The Python origin remained `90c75a4251867cc9ca4dd61118e43c04782bd5ca`.
- Production MoneyMaker webhook still returned `webhook_not_configured`.
- Seed status remained 10 of 10 present, admin active, runtime seed password set and not the weak default. Unauthenticated `/api/auth/me` remained 401. No login was retried.
- Canonical Growth token remained unconfigured. Canonical actual revenue remained 0 cents.
- Python-origin Growth token remained configured, length 64, fingerprint `2a35e0522b99`. The ops echo refreshed to `2026-12-19T00:45:49.224984+00:00` and still reported `stripe_live_authorized` true, automatic outreach false, and deploy sha `b78a49cff5ed`.
- Published Growth `/api/dashboard` and `/api/version` still returned 401 without identity. The published page still shows TEST wording, an unloaded `Stripe LIVE off` status line, and the hardcoded sentence that commercial $49 / $99 pricing is authorized for LIVE checkout when safeguards pass.

This later documentation commit records the completed checks. Owners naming an approved head should use the commit they review after this record.

## Public fetch security gate

Starting head: `199da2027e570c444eb3fc8368ec852e14d566b5`.

`fetch_public_html` previously resolved a hostname, then opened the URL with a second DNS lookup. A hostname that first resolved to a public address could later resolve to a private address before the connection. Redirects rechecked the hostname, but the redirected connection also resolved DNS again.

The fetcher now resolves once, rejects any non-public address, and connects only to those validated addresses. TLS still verifies the original hostname. Each redirect is resolved and pinned the same way. The connected peer must be one of the pinned public addresses. Remote fetching stays enabled because this pinned connection path is in place.

Regression coverage rejects private DNS answers, IPv4-mapped loopback, HTTP redirects, and redirects to a hostname that resolves privately. A DNS change after validation still connects to the originally validated public address.

This environment resolves public hostnames to `198.18.0.0/15`, which is not a public address, so a live public fetch was refused here. That refusal is the expected gate, not a successful page fetch.

`render.yaml` was not changed. Canonical Render automatic deployment configuration is unchanged. Production remains `a27616fd693994a170551c2ceda74f813202c142`. Existing Growth publish notes say the live Growth pilot updates from `main` when Auto-Publish is on. Merging this branch into `main` may publish Growth. That remains a separate owner decision. This pass did not merge or deploy.
