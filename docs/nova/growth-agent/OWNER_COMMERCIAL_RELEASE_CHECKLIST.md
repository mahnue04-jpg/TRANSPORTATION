# Consolidated owner checklist — VoiceLedger + Growth (deduped)

**Prefer the single ordered procedure:** `OWNER_RELEASE_PROCEDURE.md` (same content intent; tip SHAs live there).


**Draft PRs only.** No merge, no production deploy, no live payments, no telephony
activation, no new paid cloud resources without an explicit cost approval.

Use this **single ordered list**. Do not re-bind the same secret twice. Skip any
step already completed and verified.

Current engineering tips (update when tips move):

| Product | PR | Branch | Tip (at checklist authoring) |
|---|---|---|---|
| VoiceLedger Pro | #611 | `cursor/voiceledger-delivery-credentials-9c64` | see PR head |
| Growth + AI Receptionist | #614 | `cursor/nova-growth-intake-crm-voice-9c64` | see PR head |
| Operations | #615+ | — | **out of scope** (Nova lane) |

---

## A. Once per environment (shared discipline)

1. [ ] Confirm exact-head CI green on **both** #611 and #614 tips.
2. [ ] Confirm commercial sale / live Stripe / live Twilio remain **off**.
3. [ ] Never paste Access Keys, D1 tokens, Stripe secrets, Twilio Auth Tokens,
      download tokens, or JWT secrets into git, PR comments, issues, or chat.
4. [ ] Do **not** bind VoiceLedger software-delivery secrets onto Growth,
      Receptionist, Operations, Studio, or production services.
5. [ ] Do **not** create new paid Render/Cloudflare resources without written
      cost approval (`RENDER_STAGING_OWNER_APPROVAL.md` for Growth).

---

## B. VoiceLedger — hosted private delivery (owner)

Do these **once** on `voiceledger-checkout-validation-562` only.

1. [ ] Create/confirm restricted R2 credential for `amicor-software-delivery`
      (not Operations/Studio/`amicor-prod` buckets).
2. [ ] Create a **separate** D1 Edit token (never reuse the R2 secret).
3. [ ] Bind the seven delivery env vars per `CREDENTIAL-BINDING.md` /
      `HOSTED-STAGING-ACCEPTANCE.md`. Keep `VL_CHECKOUT_MODE=disabled`.
4. [ ] Confirm `/health`: `commercial_sale: BLOCKED`, `checkout_enabled: false`,
      `cloud_delivery: ready`, `values_exposed: false`.
5. [ ] Owner-run hosted isolation: package SHA-256 match; reserved buckets 403;
      refund-after-14d does not revoke; chargeback revokes; no secret echo.
6. [ ] Separate approval later for TEST checkout (`VL_CHECKOUT_MODE=test`) —
      not implied by binding secrets.
7. [ ] Customer docs reviewed: `CUSTOMER-ACCEPTANCE.md`, license/privacy/support/refund.
8. [ ] Offline prep already green via `python3 verify_release_prep.py` + CI
      (agent-side; no secrets required).

Rollback: `OPERATOR-MIGRATION-ROLLBACK.md`. Security: `SECURITY-RELEASE-PREP.md`.

---

## C. Growth Agent — staging pin + Postgres (owner)

Prefer **pin existing** staging to the #614 tip. Do not re-provision if service exists.

1. [ ] Pin approved Growth staging service to #614 tip SHA (not production
      `amicor-health-isf` unless that is the intentional staging host and already approved).
2. [ ] `pg_dump` staging Postgres **before** Alembic upgrade.
3. [ ] Approve migration through head including `20261206_nova_ga_voice_ctrl`
      (never delete the original Growth staging DB).
4. [ ] Confirm flags: Growth enabled for staging only; live email/SMS/AI/Stripe
      hard-off; retention delete off; `REAL_VOICE` off.
5. [ ] Set staging-only secrets in vault (`WIDGET_SECRET`, JWT, etc.) — once.
6. [ ] Run `OWNER_STAGING_CHECKLIST.md`: setup → widget FAQ → CRM → book →
      mock workflow → kill switch.
7. [ ] Run `ONE_CALL_ACCEPTANCE_RUNBOOK.md` / `CONTROLLED_VOICE_TEST_PROCEDURE.md`
      (**simulator only** — no Twilio number activation).

Rollback / security: `STAGING_DEPLOY_PREP.md`. Blueprint (if new free staging needed):
`render.nova-growth-staging.yaml` + cost gate doc.

---

## D. AI Receptionist — controlled acceptance (owner)

1. [ ] Confirm `NOVA_GROWTH_AGENT_VOICE_SIMULATOR=true` and `REAL_VOICE` hard-off.
2. [ ] Complete one-call simulator sequence (FAQ → interrupt → turn_complete →
      lead → availability → book → handoff → replay).
3. [ ] Confirm no live provider calls in logs; signatures required.
4. [ ] **Do not** enable live Twilio numbers, SMS, or calendar OAuth in this gate.

---

## E. Nova Central Intelligence (once)

1. [ ] Confirm Growth `GET /api/nova/growth-agent/commercial-readiness` publishes into
      the existing Nova operational event bus (staging org only).
2. [ ] Optionally set `NOVA_NCI_REPORT_PATH` on the VoiceLedger validation host so
      entitlement issue/revoke events append as NovaOperationalEvent-shaped JSON
      (no secrets in the file).
3. [ ] Owner reviews NCI timeline for Growth leads/appointments/handoffs and
      VoiceLedger entitlement signals — **not** billed revenue.

## F. Explicitly deferred (not this checklist)

- Merge of #611 / #614
- Production deploy / production DDL unlock
- Live Stripe charges or public purchase button
- Live phone activation
- Operations Agent work (#615/#617/#618)
- Any spend beyond existing free/approved staging
