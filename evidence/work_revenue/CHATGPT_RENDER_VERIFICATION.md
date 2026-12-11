# ChatGPT Render Verification Package — Work & Revenue Staging

Exact-head CI at `a8cdf5adb8f9aca2c365331ac5755c47ee9b2e24` is accepted (321 WR + 84 autopilot).  
Hosted cron cycles at **14:00 UTC** and **16:00 UTC on 2026-12-11** were independently observed by ChatGPT.

This package prepares the **existing** cron to emit sanitized acceptance evidence into Render logs.  
No new Render services, databases, API keys for Cloud Agents, or spending.

**Production external execution remains disabled.**

---

## 1. Exact deployment configuration (reuse only)

| Field | Value |
|---|---|
| Workspace | `tea-dca5onp7lnhs73aeemog` |
| Cron service | `nova-work-discovery-staging-602` |
| Cron ID | `crn-dca5uqek1f9s738t13p0` |
| Postgres | `nova-work-db-staging-602` / `dpg-dca5ubuk1f9s738svo2g-a` |
| Database name | `nova_work_staging_602` |
| Postgres access | **Private** (`ipAllowList: []`) — do not open publicly |
| Branch | `cursor/nova-work-revenue-commercial-f277` |
| Blueprint | `render.nova-work-staging-602.yaml` |
| Root dir | `backend` |
| Schedule | `0 */2 * * *` (every two hours) |
| Start command | `PYTHONPATH=. python scripts/nova_work_autopilot_staging.py` |
| Auto deploy | **off** — manual deploy required after pull |
| Plan | existing `0.5c-512mb` cron + `0.1c-256mb` DB only |

### Required env (already intended on the cron)

Confirm in Render UI (do not paste secret values into chat):

- `APP_ENV=staging`
- `AMICOR_ENVIRONMENT=staging`
- `NOVA_WORK_AUTOPILOT_STAGING_ENABLED=true`
- `NOVA_WORK_AUTOPILOT_TWO_HOUR_STAGING=true`
- `NOVA_WORK_AUTOPILOT_APPROVED_DATABASE=nova_work_staging_602`
- `NOVA_WORK_AUTOPILOT_OWNER_ORG_ID=7ed9a152-0f34-4cb9-a5ec-f87e8c2a6021`
- `NOVA_WORK_AUTOPILOT_OWNER_USER_ID=9cf2a583-7b16-4c72-b214-6ab4d9386022`
- `NOVA_V3_LIVE_DISCOVERY_ENABLED=true`
- `NOVA_V3_EXTERNAL_SUBMISSION_ENABLED=false` ← **must stay false**
- `DATABASE_URL` from existing Postgres link (private)
- `SAM_GOV_API_KEY` already saved on Render

Render injects `RENDER_GIT_COMMIT` / `RENDER_GIT_BRANCH` automatically on deploy.

### Deploy steps (ChatGPT / owner in Render)

1. Open cron `crn-dca5uqek1f9s738t13p0`.
2. Ensure branch is `cursor/nova-work-revenue-commercial-f277`.
3. Manual **Deploy** the tip that contains `hosted_cycle_evidence` (see latest push on that branch). Do **not** blueprint-sync a second cron/DB.
4. Confirm `NOVA_V3_EXTERNAL_SUBMISSION_ENABLED=false`.
5. Trigger **Manual Run** twice in **different** two-hour UTC periods (or wait for two scheduled slots). Independent periods matter more than wall-clock spacing alone.
6. Keep Postgres private; do not add IP allowlist entries for this acceptance path.

---

## 2. Evidence emitted into cron logs

Each run prints one JSON object line with:

`evidence_type":"WR_HOSTED_ACCEPTANCE_EVIDENCE_V1"`

Fields (credential-free, count-oriented):

| Field | Meaning |
|---|---|
| `deployed_git_commit` | Exact git SHA from `RENDER_GIT_COMMIT` |
| `scheduler_execution_period` | Two-hour UTC period key |
| `database_identity` | Approved DB name + verification flags |
| `persistent_execution_records` | Marker status, opportunity/application counts |
| `federal_discovery` | SAM HTTP status + sanitized failure class/reason + count |
| `source_discovery_counts` | Per-provider result counts |
| `mandatory_qualification_results` | Qualification + rejection counts |
| `historical_opportunity_requalification` | Reused vs newly created counts |
| `duplicate_prevention` | In-cycle duplicate rejects + DB fingerprint groups |
| `enterprise_connection_status` | Config/persistence flags (live session still false until dashboard auth) |
| `external_submission` | Explicit disabled confirmation |

No API keys, DSNs, Bearer tokens, or opportunity free-text bodies are included in this line.

---

## 3. Evidence retrieval instructions (ChatGPT)

1. In Render → Cron `crn-dca5uqek1f9s738t13p0` → **Logs**.
2. For each of two independent runs (e.g. post-deploy Manual Run #1 and #2, or next two schedule slots), export/copy the log text.
3. Grep / search for: `WR_HOSTED_ACCEPTANCE_EVIDENCE_V1`
4. Copy the **full JSON line** for each run (two lines minimum, different `scheduler_execution_period`).
5. Optionally validate offline:

```bash
cd backend
PYTHONPATH=. python scripts/nova_work_hosted_staging_acceptance.py \
  --log-file /tmp/wr-cron-run-a.log \
  --log-file /tmp/wr-cron-run-b.log \
  --out ../evidence/work_revenue/hosted_staging_acceptance_from_logs.json
```

Accepted when the report status is `HOSTED_LOG_EVIDENCE_ACCEPTED` (two unique periods, schema complete, submissions disabled).

6. Return the two JSON evidence objects (or the validator report) for final GO consideration.  
   Do **not** return Postgres connection strings or `SAM_GOV_API_KEY`.

### Note on 14:00 / 16:00 UTC cycles

Those successful runs prove the hosted scheduler path. Full `WR_HOSTED_ACCEPTANCE_EVIDENCE_V1` lines require deploying the evidence-emitter commit first; then re-run or wait for two new periods.

---

## 4. Explicit non-goals

- No Cloud Agent `RENDER_API_KEY` retries
- No second cron or database
- No public Postgres
- No enabling `NOVA_V3_EXTERNAL_SUBMISSION_ENABLED`
- No production `amicor-health-isf` autopilot attachment
