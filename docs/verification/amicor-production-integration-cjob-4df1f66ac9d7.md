# Production integration — narration + active-project correction

**Target branch:** `fix/creative-studio-restore-page-20261031`  
**Base live commit:** `ae8d0a38`  
**Verified source:** PR #697 / `263a212` (selective port; histories diverge from `main`)

## Integrated into production branch

1. Active-project Build path (`ensureActiveCommercialProject` + sync presenter script before render)
2. Selected presenter script save/selection + stale audio invalidation
3. Walking commercial `preserve_full_script` + spoken-audio match gate (`LEGACY_STORYBOARD_OVERRIDE` / `NARRATION_MISMATCH`)
4. Final-promo / voice generation prefer selected presenter script over cached storyboard audio
5. Regression: `backend/tests/test_nova_creative_narration_pipeline.py`

## Preserved

Prior Creative Studio corrections on this branch (including #696 presenter_script precedence), existing projects/media, Growth Agent, Enterprise, authentication, and Stripe controls. No Render branch switch to `main`. No paid spend.
