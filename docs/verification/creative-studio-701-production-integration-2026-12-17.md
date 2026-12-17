# AMICOR Creative Studio — PR #701 production integration

**Date:** 2026-12-17 (UTC)  
**Integration branch:** `integration/creative-701-production-20261216`  
**Exact integrated commit:** `9a864336ef20091b8d677b3bdbd56ecc07fe7903`  
**Merged to main as:** `a4d0a4af63b61919b8f71257b0c2587a5fcbeed6` (PR #714)  
**Main tip (docs follow-up):** `585dbe13` (PR #715)  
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

Live flags forced false (`NOVA_CREATIVE_VIDEO_LIVE_ENABLED=false`, `NOVA_CREATIVE_KLING_LIVE_ENABLED=false`).

### Continuation re-run (2026-12-17T01:56Z UTC)

Core combined suite (genuine-motion, honesty, issue-351 + API, export gates, offline commercial, Growth S2S, Enterprise financial, payments connect security, Stripe test-verify, first-customer tenant, short drama, drama memory):

```text
118 passed, 1 skipped
```

Extra (tenant isolation, live-revenue gaps, ops-report helpers):

```text
21 passed, 1 skipped, 1 failed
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
| 5s walking proof | `/opt/cursor/artifacts/amicor-5s-genuine-kling-walking.mp4` (~4.97s) | **Not found** |
| 5s mobile faststart | `/opt/cursor/artifacts/amicor-5s-genuine-kling-walking-mobile.mp4` | **Not found** |
| 30s commercial | `/opt/cursor/artifacts/amicor-30s-genuine-kling-commercial.mp4` (~29.82s) | **Not found** |
| 30s mobile faststart | `/opt/cursor/artifacts/amicor-30s-genuine-kling-commercial-mobile.mp4` | **Not found** |

Probed production `/static/generated/...mp4` → 404. Dropbox/Drive searches empty. Binaries absent on this VM. **No new fal/Kling jobs were submitted.**

## Deploy / rollback — verified

| Host | Role | Live `frontend_build_version` | Status |
|---|---|---|---|
| **`https://amicor-health-isf.onrender.com`** | **Canonical AMICOR Health ISF** | **`a4d0a4af63b6`** | **LIVE** — PR #714 merge tip |
| `https://amicor-health-isf-py.onrender.com` | Contrast / legacy | `90c75a425186` | Still on restoration tip — **not** canonical |

### Post-deploy verification (canonical host, unauthenticated)

| Check | Result |
|---|---|
| `/frontend_build_version` → `a4d0a4af63b6` | PASS |
| `/nova/creative/` AMICOR branding + honesty copy | PASS (`not genuine photoreal walking`) |
| Two-character short drama **internal testing** UI | PASS |
| Interactive commercial player section | PASS |
| `GET /api/nova/creative/ops-report` | PASS (401 auth, not 404) |
| `GET /api/nova/creative/enterprise-status` | PASS (401 auth, not 404) |
| `GET /api/nova/creative/genuine-motion/status` | PASS (401 auth, not 404) |
| `POST …/genuine-motion/estimate` | PASS (401 auth, not 404) |
| `POST …/assemble/genuine-walking-proof` | PASS (401 auth, not 404) |
| `POST …/assemble/genuine-walking-commercial-30s` | PASS (401 auth, not 404) |
| `GET …/programs/black-history-month-2027` | PASS (401 auth, not 404) |

Keep Kling live flags **OFF** on Render. No credential rotation. No sales / public publish activation.

**Rollback:** Redeploy previous tip `90c75a42` (or `0a53dc42`) on `amicor-health-isf`; no credential rotation.

## Remaining blockers

1. Historical 5s/30s MP4 binaries not on this VM / not on production static — need owner-held files or durable media URLs for playback/ffprobe proof (no re-spend authorized).
2. Authenticated owner smoke of Enterprise reporting payloads still needs an owner session (routes confirmed 401, not 404).
3. Music / soundtrack / SFX mix still `implemented: false`.
4. Two-character photoreal drama remains preview/planning quality (internal testing UI is live).
5. Contrast host `amicor-health-isf-py` still on `90c75a42` — leave alone unless owner wants it aligned; canonical is non-`-py`.
