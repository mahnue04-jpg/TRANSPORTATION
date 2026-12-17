# AMICOR Creative Studio — PR #701 production integration

**Date:** 2026-12-17 (UTC)  
**Integration branch:** `integration/creative-701-production-20261216`  
**Exact integrated commit:** `9a864336ef20091b8d677b3bdbd56ecc07fe7903`  
**Merged to main as:** `a4d0a4af63b61919b8f71257b0c2587a5fcbeed6` (PR #714)  
**Main tip (docs follow-up):** `585dbe13` (PR #715)  
**Production baseline (pre-integration):** `0a53dc42` (#708)  
**Genuine-motion candidate:** `09fefe96` (PR #701 tip; not merged wholesale)

## What this release integrates

Reconciled the PR #701 16-file genuine-motion stack onto current production main without merging the restoration-base PR directly:

| Area | Status |
|---|---|
| Kling v3 genuine-motion estimate / status / assemble (5s + 30s) | Ported; live flags **default OFF**; hard dollar ceiling required |
| Honest free presenter preview metadata | Ported (`preview_only`, acceptance FAIL without paid motion) |
| BHM 2027 internal project skeleton + durable seed | Ported (`/programs/black-history-month-2027`) |
| Interactive commercial player UI + conversion tracking | Ported from production lineage so deploy does not drop overlays |
| #708 Enterprise / AMICOR branding / Growth S2S | Preserved from baseline |
| Creative Studio sales / public publish / LIVE Stripe | Remain **OFF** |
| Two-character short drama workflow | Drama creator labeled for **internal testing** (`index.html` + `drama.py`) |

## Canonical production deploy evidence (2026-12-17 re-verify)

**Canonical host:** `https://amicor-health-isf.onrender.com` (NOT `amicor-health-isf-py`)

| Host | Role | Live `frontend_build_version` | Status |
|---|---|---|---|
| **`https://amicor-health-isf.onrender.com`** | **Canonical AMICOR Health ISF** | **`a4d0a4af63b6`** | **LIVE** — PR #714 merge tip |
| `https://amicor-health-isf-py.onrender.com` | Contrast / legacy | `90c75a425186` | Still on restoration tip — **not** canonical |

`GET /api/health/live` on canonical:

```json
{
  "status": "ok",
  "environment": "production",
  "frontend_build_version": "a4d0a4af63b6",
  "hydration_version": "a4d0a4af63b6",
  "deploy_commit": "a4d0a4af63b61919b8f71257b0c2587a5fcbeed6",
  "deploy_branch": "main"
}
```

`GET /api/runtime/topology` confirms the same `build_version` / `deploy_commit` and `frontend_url` / `backend_url` on `amicor-health-isf.onrender.com`.

Live surface checks on canonical (no auth / no paid spend):

| Check | Result |
|---|---|
| `/static/nova-creative/index.html` | 200 — honesty copy + **Short drama creator · two-character internal testing** |
| Interactive commercial player section | PASS |
| `GET /api/nova/creative/ops-report` | **401** Authentication required (route present) |
| `GET /api/nova/creative/enterprise-status` | **401** (route present) |
| `GET /api/nova/creative/genuine-motion/status` | **401** (route present) |
| `POST …/genuine-motion/estimate` | **401** (route present) |
| `POST …/assemble/genuine-walking-proof` | **401** (route present) |
| `POST …/assemble/genuine-walking-commercial-30s` | **401** (route present) |
| `POST …/programs/black-history-month-2027` | **401** (route present) |
| `GET /api/enterprise/dashboard` | **401** (route present) |
| `/programs/black-history-month-2027` | 200 |

Do **not** treat `-py` as production for this integration. No redeploy was performed by this agent; no new infrastructure; live Kling/video flags were not enabled.

## Regression results (zero paid provider calls)

Live flags forced false:

```bash
export NOVA_CREATIVE_VIDEO_LIVE_ENABLED=false
export NOVA_CREATIVE_KLING_LIVE_ENABLED=false
export NOVA_CREATIVE_IMAGE_LIVE_ENABLED=false
export CREATIVE_STUDIO_SALES_ENABLED=false
cd backend
```

### Core suite — **118 passed, 1 skipped**

```bash
python3 -m pytest -q \
  tests/test_nova_creative_genuine_motion.py \
  tests/test_nova_creative_issue_700_motion_honesty.py \
  tests/test_nova_creative_issue_351.py \
  tests/test_nova_creative_issue_351_api.py \
  tests/test_nova_creative_export_pipeline_gate.py \
  tests/test_nova_creative_offline_commercial.py \
  tests/test_nova_growth_enterprise_s2s.py \
  tests/test_enterprise_financial_intelligence.py \
  tests/test_nova_payments_connect_security.py \
  tests/test_nova_payments_stripe_test_verify.py \
  tests/test_nova_first_customer_tenant.py \
  tests/test_nova_short_drama.py \
  tests/test_nova_drama_memory.py \
  --tb=line
# 118 passed, 1 skipped in ~65s
```

### Extra suite — **21 passed, 1 skipped, 1 failed**

```bash
python3 -m pytest -q \
  tests/test_tenant_isolation.py \
  tests/test_nova_creative_live_revenue_gaps.py \
  tests/test_nova_creative_ops_report.py \
  --tb=line
# 1 failed, 21 passed, 1 skipped
```

Sole failure is **pre-existing**: `test_nova_creative_ops_report.py::test_ops_report_endpoint_helpers_present_in_router` (APIRouter import shape). Not introduced by this integration.

Genuine-motion dry-run on this tip: `live_ready=false`, `billable_allowed=false`, `purchases_credits=false`, planning estimate **$4.76**, budget gate refuses without ceiling. No fal/Kling submit.

Earlier recorded runs on the same tip:

```text
107 passed, 2 skipped  (prior core + short drama)
96 passed, 2 skipped   (core without short-drama)
55 passed, 1 skipped   (focused post-interactive)
```

## Historical genuine-motion media (no re-spend)

| Artifact | Historical path (prior agent VM only) | Durable public URL |
|---|---|---|
| 5s walking proof | `/opt/cursor/artifacts/amicor-5s-genuine-kling-walking.mp4` (~4.97s) | **NOT FOUND** |
| 5s mobile faststart | `/opt/cursor/artifacts/amicor-5s-genuine-kling-walking-mobile.mp4` | **NOT FOUND** |
| 30s commercial | `/opt/cursor/artifacts/amicor-30s-genuine-kling-commercial.mp4` (~29.82s) | **NOT FOUND** |
| 30s mobile faststart | `/opt/cursor/artifacts/amicor-30s-genuine-kling-commercial-mobile.mp4` | **NOT FOUND** |

Re-checked 2026-12-17: local `/opt/cursor/artifacts/` empty; repo has no MP4s; Dropbox search empty; Google Drive has unrelated Nova demos only (not genuine-kling 5s/30s); production `/static/generated/...mp4` → 404 on both hosts. **No new fal/Kling jobs were submitted.**

## Two-character movie / drama workflow (internal testing)

Prepared on the integrated tip and live on canonical Creative Studio UI:

- Project type `short_drama` / **Short drama · two characters**
- UI section: **Short drama creator · two-character internal testing** (no public publish; paid providers off by default)
- Backend: `drama.py` + `test_nova_short_drama.py` / `test_nova_drama_memory.py` green in core suite
- Photoreal lip-sync / cross-shot continuity still require owner review; dry-run planning is free

## Flags / spend posture (must remain)

| Flag / gate | Required posture |
|---|---|
| `NOVA_CREATIVE_VIDEO_LIVE_ENABLED` | **OFF** |
| `NOVA_CREATIVE_KLING_LIVE_ENABLED` | **OFF** |
| Creative Studio sales / LIVE Stripe / public publish | **OFF** |
| New paid fal/Kling generation | **Forbidden** without new owner dollar authorization |
| Secret rotation | **Do not rotate** |

## Rollback

1. Redeploy previous approved tip on canonical `amicor-health-isf` (e.g. `90c75a42`, `0a53dc42`, or last known-good pre-`a4d0a4af`).
2. Or revert PR #714 merge commit on `main`.
3. Keep Kling/video live flags **OFF**. No credential rotation required.
4. Ignore `-py` host for this workflow unless intentionally used as a separate restore sandbox.

## Remaining blockers

1. Historical 5s/30s MP4 binaries still missing — need owner-held files or durable media URLs for playback/ffprobe proof (no re-spend authorized).
2. Authenticated owner smoke of Enterprise reporting payloads still needs an owner session (routes confirmed 401, not 404).
3. Pre-existing `test_ops_report_endpoint_helpers_present_in_router` failure remains (out of scope).
4. Music / soundtrack / SFX mix still `implemented: false`.
5. Two-character photoreal drama remains preview/planning quality (internal testing UI is live).
6. Agent still has **no `RENDER_API_KEY`** — further Manual Deploys require owner Render console (not needed while canonical stays on `a4d0a4af`).
7. Contrast host `amicor-health-isf-py` still on `90c75a42` — leave alone unless owner wants it aligned; canonical is non-`-py`.
