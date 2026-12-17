# AMICOR Creative Studio — main-based genuine-motion candidate

**Date:** 2026-12-16 (America/Chicago)  
**Owner directive:** Do **not** merge PR #701 (restoration-base) into production. Port genuine-motion onto current `main` while preserving #708.  
**Branch:** `cursor/creative-studio-genuine-motion-main-9ccd`  
**Base:** `origin/main` @ `0a53dc42` (includes #708 owner/financial/AMICOR branding)  
**Paid generation:** **none** on this candidate (live flags default OFF; zero-cost mocked regressions only)  
**Prior 5s/30s Kling media:** historical evidence from PR #701 only — **not** a fresh production pass

## What this candidate includes

Surgical port of the Issue #700 / PR #701 genuine-motion stack onto current main:

| Area | Change |
|---|---|
| `genuine_motion.py` | Estimate + budget gate + Kling assemble helpers |
| `kling.py` | v3 Pro I2V + lipsync durable queue |
| `walking_presenter.py` | Honest free preview (no plate-walk illusion claims) |
| `service.py` / `router.py` | Status, estimate, assemble genuine 5s/30s routes; free walking honesty |
| `flags.py` | AMICOR Creative Studio display; sales OFF; genuine-motion budget keys; capability honesty |
| `providers.py` | Absolute local plate path support |
| `interactive_commercial.py` | CTA pack helper required by honest free walking assemble |
| Tests | `test_nova_creative_genuine_motion.py`, honesty + updated #351 assertions |

## Preserved from #708 / main

- AMICOR Creative Studio branding / display name
- Enterprise financial intelligence surfaces
- Growth Agent / Growth–Enterprise S2S tests green
- Stripe LIVE blocked; Creative Studio sales disabled
- Auth / existing production records untouched
- Photo restore + generative video **routes present**, live spend **OFF** by default:
  - `POST /projects/{id}/generate/image-edit` (edit/restore)
  - `POST /projects/{id}/generate/video`

## Zero-cost regression results (this candidate)

Command (live flags forced false):

```text
pytest \
  test_nova_creative_genuine_motion.py \
  test_nova_creative_issue_700_motion_honesty.py \
  test_nova_creative_issue_351.py \
  test_nova_creative_issue_351_api.py \
  test_nova_creative_export_pipeline_gate.py \
  test_nova_creative_offline_commercial.py \
  test_nova_creative_caption_fallback.py \
  test_nova_creative_final_completion.py \
  test_nova_creative_director_growth_plan.py \
  test_enterprise_financial_intelligence.py \
  test_nova_growth_enterprise_s2s.py
```

**Result: 59 passed, 1 skipped** (no paid provider calls).

Pre-existing main collection issue (out of scope): `test_nova_creative_studio_download_repair.py` imports missing `commercial_complete_allowed` from `export.py`.

## Documented gaps (not in this candidate)

1. **Interactive commercial player UI on main** — first-party overlays / consent CTA / conversion summary live on the PR #701 / #699 restoration lineage (`index.html` interactive section + related `creative.js`/`creative.css` routes). Current main retains #708 branding without that player section. Backend `interactive_commercial` pack helper is ported for assemble metadata; full interactive-player routes/UI remain a follow-up.
2. **Two-character drama** — not implemented as a photoreal dual-performer pipeline (planning/storyboard only).
3. **Music / soundtrack / hip-hop / SFX mix** — `music_soundtrack_hiphop_sfx_mix.implemented=false` (storyboard mood text only).
4. **Fresh paid Kling generation / Render deploy / sales / public publish** — explicitly out of scope for this candidate.

## Rollback plan

1. Do not merge this PR; or revert the merge commit on `main`.
2. Alternatively reset the feature branch to `origin/main` @ `0a53dc42`.
3. Keep Render `amicor-health-isf` on the previously approved production commit; do **not** enable `NOVA_CREATIVE_VIDEO_LIVE_ENABLED` / `NOVA_CREATIVE_KLING_LIVE_ENABLED` without a new owner dollar ceiling.
4. No credential rotation required for rollback.

## Spend / flags posture

| Flag / gate | Candidate default |
|---|---|
| `NOVA_CREATIVE_VIDEO_LIVE_ENABLED` | false |
| `NOVA_CREATIVE_KLING_LIVE_ENABLED` | false (via video live) |
| `NOVA_CREATIVE_IMAGE_LIVE_ENABLED` | false |
| `CREATIVE_STUDIO_SALES_ENABLED` | false |
| Cumulative genuine-motion budget | hard ceiling via `NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD` / spent ledger |
| Auto top-up / token rotation | none |

## Dec 16 owner integration verification (exact-head)

**Directive:** coordinated integration/deploy only after verified regression; do not wholesale-merge restoration branch.

### Divergence (confirmed)
| Compare | Result |
|---|---|
| `main` `0a53dc42` vs #701 tip `09fefe96` | **124 ahead / 149 behind** |
| `main` vs candidate `d6a9e4a9` (+ops-report test fix) | 1 commit ahead of main (main is ancestor) |

### Historical media (zero provider calls)
ffprobe + frame extract under `/opt/cursor/artifacts/owner-verify-2026-12-16/`:

| File | Duration | Codecs | OK |
|---|---:|---|---|
| `amicor-5s-genuine-kling-walking.mp4` | 4.967s | h264+aac | yes |
| `amicor-5s-genuine-kling-walking-mobile.mp4` | 4.967s | h264+aac | yes |
| `amicor-30s-genuine-kling-commercial.mp4` | 29.823s | h264+aac | yes |
| `amicor-30s-genuine-kling-commercial-mobile.mp4` | 29.833s | h264+aac | yes |

Visual frame review (5s): standing → mid-stride walk → continued gait; stable office BG; consistent Genova navy/white identity; mouth open/speaking poses. 30s frames: full-body presenter, stable BG, speaking smile mid-timeline.

### Exact-head local regressions (candidate)
| Suite | Result |
|---|---|
| Tenant + Growth S2S + WR owner/completion/hardening + Enterprise financial + Creative ops/live-gaps | **80 passed, 1 skipped** |
| Creative genuine/honesty/#351/offline/export/montage/presenter | **35 passed, 2 skipped** |
| Auth + Stripe (local agent env) | 24 failed / 14 passed — **identical on untouched `main` baseline**; not candidate-induced. GitHub CI on #713 already green for WR/Render/Creative. |

### Live Render rollback point (pre-deploy)
- Host: `https://amicor-health-isf-py.onrender.com`
- `deploy_commit`: `90c75a4251867cc9ca4dd61118e43c04782bd5ca`
- `deploy_branch`: `fix/creative-studio-restore-page-20261031`
- Agent **has no `RENDER_API_KEY`** — Manual Deploy is owner/operator action after merge.

### Flags (unchanged)
Paid generation OFF; sales OFF; no spend; no credential rotation.

## Supersession note (2026-12-16 evening, America/Chicago)

Genuine-motion production integration landed via **PR #714** merge `a4d0a4af` on `main` and is LIVE on canonical `https://amicor-health-isf.onrender.com` (`deploy_branch=main`). This branch now retains only the leftover **ops-report router test fix** (`creative_router.routes`) plus verification notes — not a second motion port.

Historical 5s/30s MP4s remain on the original agent VM at `/opt/cursor/artifacts/amicor-*-genuine-kling-*.mp4` with ffprobe evidence in `owner-verify-2026-12-16/` (zero re-spend).

