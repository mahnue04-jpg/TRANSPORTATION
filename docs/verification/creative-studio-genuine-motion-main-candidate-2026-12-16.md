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
