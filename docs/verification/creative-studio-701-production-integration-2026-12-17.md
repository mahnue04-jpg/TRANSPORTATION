# AMICOR Creative Studio — PR #701 production integration

**Date:** 2026-12-17 (UTC)  
**Branch:** `integration/creative-701-production-20261216`  
**Production baseline:** `0a53dc42` (#708 AMICOR branding / Enterprise financial strip)  
**Genuine-motion candidate:** `09fefe96` (PR #701 tip)  
**Prior main-port candidate:** `d6a9e4a9` (PR #713)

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
| Two-character short drama workflow | Existing drama creator labeled for internal testing |

## Regression results (zero paid provider calls)

Live flags forced false:

```text
96 passed, 2 skipped  (core + tenant + stripe-test-verify + live-revenue-gaps)
```

Focused re-check after interactive port:

```text
55 passed, 1 skipped
```

Pre-existing main failures **not introduced by this branch**:

- `test_nova_creative_ops_report.py::test_ops_report_endpoint_helpers_present_in_router` (APIRouter import shape)
- `test_nova_payments_readiness.py::test_payments_readiness_page_and_nav` (home nav href)

Genuine-motion dry-run under ceiling: `dry_run=true`, `purchases_credits=false`, `true_ai_motion_synthesis` not claimed for free path.  
BHM seed merges into existing project metadata and persists a script asset without wiping records.

## Historical genuine-motion media (no re-spend)

Prior 5s / 30s Kling artifacts from the Dec 15 controlled $5 run remain **historical evidence only**:

| Artifact | Historical path (prior agent VM) |
|---|---|
| 5s walking proof | `/opt/cursor/artifacts/amicor-5s-genuine-kling-walking.mp4` (~4.97s) |
| 5s mobile faststart | `/opt/cursor/artifacts/amicor-5s-genuine-kling-walking-mobile.mp4` |
| 30s commercial | `/opt/cursor/artifacts/amicor-30s-genuine-kling-commercial.mp4` (~29.82s) |
| 30s mobile faststart | `/opt/cursor/artifacts/amicor-30s-genuine-kling-commercial-mobile.mp4` |

Those binaries are **not** present on this integration agent VM. Playback/download verification against production must use owner-authenticated Creative Studio asset URLs once media is confirmed on the durable disk, or the owner-held downloads from the Dec 15 run. **No new fal/Kling jobs were submitted for this integration.**

## Deploy / rollback

- Target service: **`amicor-health-isf`** / `https://amicor-health-isf-py.onrender.com`
- Keep `NOVA_CREATIVE_VIDEO_LIVE_ENABLED` and `NOVA_CREATIVE_KLING_LIVE_ENABLED` **OFF** on Render
- Rollback: redeploy previous production tip (or reset to `0a53dc42`); no credential rotation required
- This agent has **no Render API key**; GitHub merge to the Render-connected branch + Manual Deploy may be required

## Remaining blockers

1. Historical 5s/30s MP4 binaries not on this VM — need owner-held files or durable production media URLs for playback proof.
2. No Render API credential in this environment — cannot trigger Manual Deploy from the agent alone.
3. Music / soundtrack / SFX mix still `implemented: false`.
4. Two-character photoreal drama remains preview/planning quality (not genuine dual-performer continuity).
5. Production host was previously serving restoration-lineage Creative UI; after this deploy it will serve main+#701 integration (interactive player preserved in this branch).
