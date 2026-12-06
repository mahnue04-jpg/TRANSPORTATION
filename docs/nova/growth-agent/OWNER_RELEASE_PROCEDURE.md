# Owner release procedure — VoiceLedger + Growth (single path)

This is the **one** owner procedure for commercial release preparation.
Do not re-bind the same secrets twice. Do not treat CI green as merge/live approval.

**Engineering tips (exact-head CI green as of this procedure):**

| Product | PR | Branch | Tip SHA |
|---|---|---|---|
| VoiceLedger Pro | #611 | `cursor/voiceledger-delivery-credentials-9c64` | PR tip (engineering green `3e146366`; owner-procedure sync may follow) |
| Growth + AI Receptionist | #614 | `cursor/nova-growth-intake-crm-voice-9c64` | PR tip (engineering green `7707d5c4`; owner-procedure sync may follow) |
| Operations | — | **Out of scope** | — |

**Observed hosted drift (do not claim acceptance until cleared):**

| Surface | Status vs tip |
|---|---|
| `voiceledger-pro-staging-v15.onrender.com` | Still **v1.6** (no 1.7.0-rc.1; **0** language options; missing other-language parse note). Tip local preview passes `staging_drift_check.py`. |
| `voiceledger-checkout-validation-562` `/health` | Reachable: `checkout_enabled:false`, `cloud_delivery:ready`, but **missing tip fields** `commercial_sale` / `values_exposed` — older deploy than tip `3e146366`. Isolation/package SHA still owner-only. |
| `nova-growth-validation-490.onrender.com` | **Live** (`/api/health` → `2026.08.01-phase56a-fast-boot.1`). Growth-agent routes partially present (auth 401) but tip routes `/api/nova/growth-agent/commercial-readiness` and `/api/nova/commercial-products` are **404** — not on tip. |
| `nova-growth-staging` / `amicor-nova-growth-staging` | 404 (not provisioned / not reachable). |

Prefer pinning **existing** `nova-growth-validation-490` to tip `7707d5c4`. Free blueprint `render.nova-growth-staging.yaml` only if no service exists and free slots remain (no paid upgrade).

---

## Safe integration order (owner)

1. Confirm tips above still exact-head CI green.
2. **VL preview:** redeploy staging static/preview host to tip `3e146366`; gate with `cd voiceledger-commerce && python3 staging_drift_check.py <url>` (exit 0).
3. **VL delivery:** bind secrets once on `voiceledger-checkout-validation-562` only; keep `VL_CHECKOUT_MODE=disabled`; confirm `/health` (`commercial_sale: BLOCKED`, `cloud_delivery: ready`, `values_exposed: false`); run isolation probe.
4. **Growth:** `pg_dump` staging DB → pin `nova-growth-validation-490` to `7707d5c4` → Alembic through `20261206_nova_ga_voice_ctrl` → hard-off live Stripe/Twilio/`REAL_VOICE`.
5. **Receptionist:** simulator-only acceptance (`ONE_CALL_ACCEPTANCE_RUNBOOK.md`).
6. **NCI:** authenticated `GET /api/nova/commercial-products` + growth commercial-readiness on staging org; optional VL `NOVA_NCI_REPORT_PATH`.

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
7. Before claiming hosted preview acceptance, run `python3 staging_drift_check.py <staging-url>` — exit 0 only when 1.7.0-rc.1 markers and 15 languages are present.

**Rollback:** redeploy previous known-good VL preview SHA; disable checkout; see `OPERATOR-MIGRATION-ROLLBACK.md`. Security: `SECURITY-RELEASE-PREP.md`.

---

## 2. Growth Agent — staging pin + Postgres (once)

Pin existing service **`nova-growth-validation-490`** (`srv-dbqv8ip5efls73dtpmo0`) to tip `7707d5c4`.

1. Offline migrate check: `pytest -q tests/test_nova_growth_voice_migration_schema.py` (+ `scripts/validate_growth_migration_head.py` if present).
2. `pg_dump` staging Postgres before migrate.
3. Pin Render branch/commit to tip SHA; apply Alembic through `20261206_nova_ga_voice_ctrl`.
4. Never delete the original Growth staging DB.
5. Flags: Growth on for staging; live email/SMS/AI/Stripe/Twilio **hard-off**; retention delete off; `REAL_VOICE` off; simulator may be on.
6. Vault staging secrets once (`WIDGET_SECRET`, JWT, etc.).
7. Run `OWNER_STAGING_CHECKLIST.md` (setup → CRM → book → mock workflow → kill switch).
8. Confirm authenticated `GET /api/nova/growth-agent/commercial-readiness` (`live_payments: false`) and `GET /api/nova/commercial-products`.

**Rollback:** redeploy previous SHA on the same service; restore `pg_dump` only if schema must be undone; keep retention-delete false. Details: `STAGING_DEPLOY_PREP.md`.

---

## 3. AI Receptionist — controlled acceptance (simulator only)

1. `NOVA_GROWTH_AGENT_VOICE_SIMULATOR=true`, `REAL_VOICE` hard-off.
2. Execute `ONE_CALL_ACCEPTANCE_RUNBOOK.md` / `CONTROLLED_VOICE_TEST_PROCEDURE.md`.
3. Required sequence: FAQ → interrupt → listening_complete → lead → availability → book → handoff; plus missed_call path.
4. **Do not** activate Twilio numbers or place/receive real calls.

---

## 4. Nova Central Intelligence (once)

1. Growth commercial activity publishes via `nova_event_bus` on audit/handoff/readiness (tip also exposes durable DB analytics on commercial-products).
2. Owner: confirm staging org `growth.*` / readiness / revenue_reporting signals appear (not billed).
3. Optional VL: ingest `NOVA_NCI_REPORT_PATH` JSON into the same operational timeline if desired.

---

## 5. Explicitly deferred (separate approvals)

- Merge of #611 / #614
- Production deploy / production DDL unlock
- Live Stripe charges or public purchase button
- Live phone activation
- Operations Agent work
- Any new paid Render/Cloudflare spend without cost gate
