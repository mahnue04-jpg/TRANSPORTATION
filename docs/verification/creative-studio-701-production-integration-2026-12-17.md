# AMICOR Creative Studio — PR #701 production integration

**Date:** 2026-12-17 (UTC)  
**Integration branch:** `integration/creative-701-production-20261216`  
**Exact integrated commit:** `9a864336ef20091b8d677b3bdbd56ecc07fe7903`  
**Merged to main as:** `a4d0a4af` (PR #714)  
**Production baseline:** `0a53dc42` (#708)  
**Genuine-motion candidate:** `09fefe96` (PR #701 tip)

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

## Regression results (zero paid provider calls)

Live flags forced false. Combined suite (tenant isolation, Stripe test-verify, payment security subset, genuine-motion, honesty, issue-351, export gates, offline commercial, Growth S2S, Enterprise financial, short drama):

```text
107 passed, 2 skipped  (core suite + short drama; 2026-12-17 re-run)
```

Earlier recorded runs on the same tip:

```text
96 passed, 2 skipped   (core without short-drama)
55 passed, 1 skipped   (focused post-interactive)
198 passed, 1 skipped, 1 failed  (broader; sole failure = pre-existing payments readiness home nav)
```

Pre-existing main failures **not introduced by this branch**:

- `test_nova_creative_ops_report.py::test_ops_report_endpoint_helpers_present_in_router` (APIRouter import shape)
- `test_nova_payments_readiness.py::test_payments_readiness_page_and_nav` (home nav href)

Genuine-motion dry-run: `live_ready=false`, estimate `$4.76` planning-only, `billable_allowed=false`, budget gate refuses without ceiling. No fal/Kling submit.  
BHM seed merges into existing project metadata and persists a script asset without wiping records.

## Historical genuine-motion media (no re-spend)

| Artifact | Historical path (prior agent VM only) | Durable public URL |
|---|---|---|
| 5s walking proof | `/opt/cursor/artifacts/amicor-5s-genuine-kling-walking.mp4` (~4.97s) | **Not found** |
| 5s mobile faststart | `/opt/cursor/artifacts/amicor-5s-genuine-kling-walking-mobile.mp4` | **Not found** |
| 30s commercial | `/opt/cursor/artifacts/amicor-30s-genuine-kling-commercial.mp4` (~29.82s) | **Not found** |
| 30s mobile faststart | `/opt/cursor/artifacts/amicor-30s-genuine-kling-commercial-mobile.mp4` | **Not found** |

Probed production `/static/generated/...mp4` → 404. Dropbox/Drive searches empty. Binaries absent on this VM. **No new fal/Kling jobs were submitted.**

## Deploy / rollback

- Target: **`amicor-health-isf`** / `https://amicor-health-isf-py.onrender.com`
- GitHub: PR #714 **merged** to `main` at `a4d0a4af` (contains `9a864336`)
- Live production at report time: still `deploy_commit=90c75a425186…` on `restore/creative-studio-restore-page-20261031`
- Agent has **no `RENDER_API_KEY`** — cannot Manual Deploy or switch Render branch from here
- **Owner action required:** In Render, point `amicor-health-isf` at `main` (or this tip) and Manual Deploy `a4d0a4af` / `9a864336`. Keep Kling live flags **OFF**.
- Rollback: redeploy `90c75a42` (or `0a53dc42`); no credential rotation

## Remaining blockers

1. Historical 5s/30s MP4 binaries not on this VM / not on production static — need owner-held files or durable media URLs for playback proof.
2. No Render API credential — production still on restoration tip until owner Manual Deploy.
3. Music / soundtrack / SFX mix still `implemented: false`.
4. Two-character photoreal drama remains preview/planning quality (internal testing UI ready).
