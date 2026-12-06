# Owner release procedure — VoiceLedger + Growth (single path)

This is the **one** owner procedure for commercial release preparation.
Do not re-bind the same secrets twice. Do not treat CI green as merge/live approval.

**Engineering tips (verify on PR before acting):**

| Product | PR | Branch | Tip at last engineering update |
|---|---|---|---|
| VoiceLedger Pro | #611 | `cursor/voiceledger-delivery-credentials-9c64` | see PR head |
| Growth + AI Receptionist | #614 | `cursor/nova-growth-intake-crm-voice-9c64` | see PR head |
| Operations | — | **Out of scope** | — |

Prefer pinning an **existing** Growth staging service to the #614 tip. The blueprint
`docs/nova/growth-agent/render.nova-growth-staging.yaml` is corrected to branch
`cursor/nova-growth-intake-crm-voice-9c64` and Alembic head `20261206_nova_ga_voice_ctrl`
— apply only if no staging service exists and free slots remain (no paid upgrade).

---

## 0. Preconditions (once)

1. Confirm exact-head CI green on both PR tips.
2. Confirm commercial sale / live Stripe / live Twilio remain **off**.
3. Never paste secrets into git, PR comments, issues, or chat.
4. Do not bind VL software-delivery secrets onto Growth, Receptionist, Ops, Studio, or prod hosts.
5. Do not create new paid cloud resources without written cost approval.

---

## 1. VoiceLedger — hosted private delivery (once)

Service: `voiceledger-checkout-validation-562` only.

1. Bind the seven delivery env vars per `CREDENTIAL-BINDING.md` / `HOSTED-STAGING-ACCEPTANCE.md`.
2. Keep `VL_CHECKOUT_MODE=disabled` until a **separate** TEST-checkout approval.
3. Confirm `/health`: `commercial_sale: BLOCKED`, `checkout_enabled: false`, `cloud_delivery: ready`, `values_exposed: false`.
4. Owner-run hosted isolation: package SHA match; reserved buckets 403; chargeback revokes; no secret echo.
5. Optional: set `NOVA_NCI_REPORT_PATH` so entitlement/download/recovery events append as NCI-shaped JSON.
6. Customer acceptance criteria: `CUSTOMER-ACCEPTANCE.md`. Offline prep: `python3 verify_release_prep.py`.
7. Before claiming hosted preview acceptance, run `python3 staging_drift_check.py <staging-url>` — exit 0 only when 1.7.0-rc.1 markers and 15 languages are present (today’s public staging still serves v1.6; redeploy tip first).

Rollback: `OPERATOR-MIGRATION-ROLLBACK.md`. Security: `SECURITY-RELEASE-PREP.md`.

---

## 2. Growth Agent — staging pin + Postgres (once)

Prefer pinning an **existing** staging service to the #614 tip.

1. `pg_dump` staging Postgres before migrate.
2. Pin service to #614 tip SHA; approve Alembic through `20261206_nova_ga_voice_ctrl`.
3. Never delete the original Growth staging DB.
4. Flags: Growth on for staging; live email/SMS/AI/Stripe/Twilio **hard-off**; retention delete off; `REAL_VOICE` off.
5. Vault staging secrets once (`WIDGET_SECRET`, JWT, etc.).
6. Run `OWNER_STAGING_CHECKLIST.md` (setup → CRM → book → mock workflow → kill switch).
7. Open owner dashboard metrics; confirm `GET /commercial-readiness` shows `live_payments: false` and NCI publish counts.

Rollback: `STAGING_DEPLOY_PREP.md`.

---

## 3. AI Receptionist — controlled acceptance (simulator only)

1. `NOVA_GROWTH_AGENT_VOICE_SIMULATOR=true`, `REAL_VOICE` hard-off.
2. Execute `ONE_CALL_ACCEPTANCE_RUNBOOK.md` / `CONTROLLED_VOICE_TEST_PROCEDURE.md`.
3. Required sequence: FAQ → interrupt → listening_complete → lead → availability → book → handoff; plus missed_call path.
4. **Do not** activate Twilio numbers or place/receive real calls.

---

## 4. Nova Central Intelligence (once)

1. Growth commercial activity already publishes via `nova_event_bus` on audit/handoff/readiness.
2. Owner: open Nova live events / intelligence for the staging org and confirm `growth.*` / readiness / revenue_reporting signals appear (not billed).
3. Optional VL: ingest `NOVA_NCI_REPORT_PATH` JSON into the same operational timeline if desired.

---

## 5. Explicitly deferred (separate approvals)

- Merge of #611 / #614
- Production deploy / production DDL unlock
- Live Stripe charges or public purchase button
- Live phone activation
- Operations Agent work
- Any new paid Render/Cloudflare spend without cost gate
