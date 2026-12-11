# Work & Revenue — Final Hosted Activation Acceptance

**Consolidation tip:** `c64ae1f3` (+ this activation docs commit)  
**Date:** 2026-12-11  
**Determination:** **NO-GO** for production external execution / hosted cron certification

No fabricated hosted cycles, submissions, awards, or revenue.

---

## A. Existing infrastructure (verified)

| Resource | Evidence | Status |
|---|---|---|
| Production web `amicor-health-isf` | Live `GET /api/health/live` → `environment=production`, commit `b3084d2c` | **Do not** attach WR staging autopilot here |
| Production Work UI | `https://amicor-health-isf-py.onrender.com/nova/work` → 200 | Available; dashboard API requires auth (401) |
| Staging Postgres `nova-work-db-staging-602` | GitHub deployment `8314201821` success; Render dashboard `dpg-dca5ubuk1f9s738svo2g-a` | **Exists** (provisioned 2026-12-05) |
| Staging cron `nova-work-discovery-staging-602` | Blueprint in `render.nova-work-staging-602.yaml` (branch already pointed at consolidation) | **Not confirmed running** — no GitHub deployment/status for the cron service itself |
| Proposed alternate cron | `render.nova-work-autopilot-cron.proposed.yaml` | Proposal only; would create **additional** paid cron — **do not use** if 602 exists |
| This agent’s Render API token | Absent | Cannot trigger hosted cron or read DB from here |
| Operating cost notes | Cron plan `0.5c-512mb` + DB `0.1c-256mb` in blueprint; Render cron minimum monthly charge applies | Reuse existing DB; avoid second DB/cron |

Exact owner steps and env values: `HOSTED_ACTIVATION_OWNER_PACKAGE.json`

---

## B. Discovery connections

| Source | Status |
|---|---|
| `SAM_GOV_API_KEY` | **Not** in agent env or Cursor app-secrets inventory — cannot securely reuse |
| Minnesota public procurement | Live OK (including capability-focused queries) |
| MN SWIFT authenticated | Prepared in adapter; needs owner secrets + approved URL on staging |
| UNGM | AUTH_REQUIRED without credentials on staging |
| Commercial RFP API | SOURCE_UNAVAILABLE without `WR_COMMERCIAL_RFP_API_URL` |
| Focused buyer-intent queries (software/spreadsheet/CRM/admin/research) | 10 unique listings; max score **5.21**; **0** ≥8.5 Qualified |

Evidence: `hosted_activation_discovery_focused_20261211.json`  
Mandatory qualifications and 8.5 threshold **preserved** (not relaxed).

---

## C. Independent hosted scheduler

| Required proof | Result |
|---|---|
| Configure existing staging cron for two-hour | YAML ready on branch; **hosted enable/deploy not performed** (no Render API; no new spend) |
| Two independently triggered **hosted** cycles | **Not demonstrated** |
| Hosted PostgreSQL persistence / heartbeat | Local disposable Postgres evidence exists from prior pass; **not** hosted |
| Operation without ChatGPT/Cursor open | Code path is independent once cron is enabled on Render |

---

## D. Commercial execution

| Item | Result |
|---|---|
| Permitted Gmail identity | **Connected** via Cursor Gmail MCP: primary `mahnue04@gmail.com` (matches staging enrollment email) |
| Master Work Profile | Soft owner-approved defaults present; `externally_ready=false` until explicit release |
| Genuinely Qualified ≥8.5 opportunities | **0** this session → no WR-prepared approved submission |
| Owner approval for first WR system submission | Not requested — no qualifying opportunity |
| WR ledger confirmed submissions | **0** |
| Buyer responses in WR system | **0** |

**Related AMICOR activity (Gmail, not WR ledger):** owner SENT recent RFP outreach (e.g. Lund website redesign, AKF Salesforce data-quality, CDI website RFP, Friends of Saint Paul Public Library). These show the Gmail channel works and commercial acquisition continues, but they are **not** counted as Work & Revenue system submission receipts unless linked with WR transport evidence.

**Inbound buyer signal:** Wholesome Wave Development Support RFP email (deadline **2026-12-15**, submit PDF to `casey@wholesomewave.org`). Automated qualification from email body only (PDF not parsed): **Insufficient evidence**, score **5.47**, not priority ≥8.5. Draft proposal package prepared for owner review only — **no send**. Evidence: `wholesome_wave_rfp_qualification_20261211.json`.

---

## E. Enterprise Dashboard

- Production `/nova/work` loads; authenticated dashboard remains protected (401 without session).
- Consolidation branch includes enterprise evidence panel + scheduler honesty fields.
- Hosted WR execution records **cannot** be connected until staging cron writes scheduler jobs into `nova_work_staging_602` and an authenticated staging/prod dashboard session reads them.
- Desktop/mobile screenshots from prior activation pass remain under `evidence/work_revenue/screenshots/`.

---

## F. Final release

- PR #628 tip `f7860e40` is an ancestor of consolidation; #603 stack underlies it; #639/#640 UID packages partially overlapped via WR-safe evidence merge.
- Exact-head local suites previously: 321 WR + 84 staging autopilot with disposable Postgres.
- GitHub Actions workflow_dispatch still **403** for this integration.
- Rollback: keep `NOVA_V3_EXTERNAL_SUBMISSION_ENABLED=false`; do not sync proposed extra cron; leave production `render.yaml` unchanged; disable staging autopilot flag if needed.

**Production authorization:** not granted; not requested beyond this consolidated owner package.

---

## One consolidated owner request

1. In Render, confirm DB `dpg-dca5ubuk1f9s738svo2g-a` / `nova_work_staging_602`, then locate or enable **only** cron `nova-work-discovery-staging-602` on branch `cursor/nova-work-revenue-commercial-f277` (reuse existing paid resources; no second DB/cron).  
2. Set staging secrets on that cron (dashboard, not chat): `SAM_GOV_API_KEY`; optional MN SWIFT / UNGM / `WR_COMMERCIAL_RFP_API_URL`.  
3. Confirm env flags per `HOSTED_ACTIVATION_OWNER_PACKAGE.json` (staging-only; submission still false).  
4. Produce **two hosted** cron runs with exported scheduler evidence / source results.  
5. After a genuine ≥8.5 Qualified opportunity, approve the first WR-tracked Gmail submission to a named recipient.  
6. Separately authorize any production merge/release of the draft PR stack.

---

## GO / NO-GO

**NO-GO** — hosted two-cycle acceptance, credentialed SAM discovery, and WR-ledger submissions remain incomplete.  

**Ready for owner-hosted enablement** using existing staging DB `dpg-dca5ubuk1f9s738svo2g-a` and the prepared consolidation branch blueprint.
