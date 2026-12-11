# Work & Revenue — Hosted Staging Acceptance Status

**Exact head:** `a8cdf5adb8f9aca2c365331ac5755c47ee9b2e24`  
**Branch:** `cursor/nova-work-revenue-commercial-f277`  
**Verified Render resources (owner-confirmed):**
- Workspace: `tea-dca5onp7lnhs73aeemog`
- Cron: `crn-dca5uqek1f9s738t13p0`
- PostgreSQL: `dpg-dca5ubuk1f9s738svo2g-a`
- `SAM_GOV_API_KEY`: saved on Render (not injected into this Cloud Agent)
- Schedule: every two hours

**External submissions:** remain disabled.

---

## Exact-head CI (this session)

| Check | Result |
|---|---|
| Default staging CLI (flags off) | `BLOCKED`, `external_submission_allowed=false` |
| Staging autopilot / Postgres suite | **84 passed** |
| Full Work & Revenue suite | **321 passed** |

Evidence: `exact_head_ci_a8cdf5ad.json`

---

## Hosted cycles / federal discovery / Postgres readback

| Check | Result |
|---|---|
| Trigger two independent hosted cron runs | **Blocked** — `RENDER_API_KEY` not available to this Cloud Agent |
| Read cron job status/logs via Render API | Blocked (same) |
| Connect to private staging Postgres from agent | Not available (`ipAllowList` private; no DSN injected) |
| SAM.gov live discovery from this agent | Blocked — key is on Render only (correct); must be proven via cron output |
| Enterprise Dashboard hosted readback | Pending hosted cycle evidence in `nova_work_staging_602` |

Acceptance harness prepared: `backend/scripts/nova_work_hosted_staging_acceptance.py`  
(runs when `RENDER_API_KEY` is present; does not create infrastructure or enable submissions)

---

## Production readiness

**NOT production ready / NO-GO for production external execution.**

**Staging readiness:** code + exact-head CI are green; Render cron/DB/SAM are owner-configured. Hosted two-cycle acceptance evidence still requires agent access to Render API (or owner-exported job logs + DB readback JSON).

---

## One remaining owner action

Add Cloud Agent secret **`RENDER_API_KEY`** (Render → Account Settings → API Keys). Do not paste into chat. After it is injected, re-run:

```bash
cd backend && PYTHONPATH=. python scripts/nova_work_hosted_staging_acceptance.py
```

That script will trigger two independent runs of `crn-dca5uqek1f9s738t13p0`, record job IDs/statuses, and write `evidence/work_revenue/hosted_staging_acceptance_render.json`.
