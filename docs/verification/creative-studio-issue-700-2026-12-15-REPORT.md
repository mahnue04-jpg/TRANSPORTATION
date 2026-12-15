# AMICOR Creative Studio — Issue #700 engineering correction report

**Date:** 2026-12-15 (America/Chicago)  
**Company:** AMICOR HEALTH ISF LLC  
**Branch:** `cursor/creative-studio-genuine-motion-repair-9ccd`  
**Base lineage:** `fix/creative-studio-restore-page-20261031` (production Creative Studio tip; PR #699 already merged)  
**Reference:** GitHub Issue #700; PR #698 merge blocker analyzed separately

## 1. Root-cause analysis

The free local “walking presenter” path in `walking_presenter.py` was a **plate-walk illusion**:

1. A Genova still was translated each frame with `x_shift` / `y_shift`.
2. Missing edge pixels were filled by **stretching 1px border strips**, which shook the background and deformed edges.
3. An **ellipse mouth overlay** was drawn from a phoneme/RMS envelope and labeled as lip sync.
4. Metadata incorrectly certified success: `full_body_walking=true`, `lip_sync=true`, while `true_ai_motion_synthesis=false` and `motion_engine=local_plate_walk_illusion`.

That matches owner-reported shaking backgrounds and absence of genuine walking.

## 2. Authorized motion inventory (zero additional spend)

| Capability | Status | Spend |
|---|---|---|
| Static Genova plate + edge-tts + captions | Implemented (preview only) | Free |
| Illustrated stick-figure preview | Implemented (explicitly labeled) | Free |
| Local Ken Burns / FFmpeg scene fallback | Implemented (not genuine motion) | Free |
| OpenAI image generate/edit/restore | Routes exist; live OFF by default | Spend-gated |
| Runway / Kling (fal) image-to-video | Routes exist; live OFF | Spend-gated |
| D-ID talking presenter | Routes exist; live OFF | Spend-gated |
| Genuine photoreal full-body walking + facial/lip synthesis | **Unavailable without owner-approved paid credits** | Paid Kling/D-ID |
| Music / hip-hop / SFX / mix / master | **Not implemented** (`music_mood_note` text only) | N/A |
| Movie planning + durable assemble | Partial (script/storyboard/FFmpeg export) | Free planning; photoreal motion still paid |

**Verdict:** Genuine photoreal character walking cannot be completed with currently authorized zero-spend resources. Exact dependency: owner-approved **Kling (fal) and/or D-ID** credits + live flags. This agent did not purchase credits or enable paid live flags.

## 3. Code corrections implemented

- Removed whole-image plate translation, edge stretch, and artificial mouth overlays for photoreal plates.
- Static identity paste only; on-frame label: `STATIC PLATE PREVIEW — not genuine walking`.
- Honest metadata: `full_body_walking=false`, `lip_sync=false`, `true_ai_motion_synthesis=false`, `preview_only=true`, `acceptance_gate_genuine_walking=FAIL`, `motion_engine=static_presenter_plate_preview` (or illustrated).
- Service/job messages and Studio UI copy no longer claim phoneme lip sync walking success.
- Capability labels enumerate music as placeholder and movie engine as partial.
- BHM February 2027 reusable internal project skeleton (`bhm_2027.py` + owner routes). No public publish.
- Display name **AMICOR Creative Studio** preserved; technical route ids unchanged.
- Creative Studio sales remain disabled (`CREATIVE_STUDIO_SALES_ENABLED=false`, ops strip `commercial_sale=BLOCKED`).

## 4. Automated tests

Executed locally on this branch:

- `tests/test_nova_creative_issue_700_motion_honesty.py` — pass
- `tests/test_nova_creative_final_completion.py` — pass
- `tests/test_nova_creative_issue_351.py` — pass (assertions updated for honest metadata)
- `tests/test_nova_creative_issue_351_api.py` — pass
- `tests/test_nova_creative_offline_commercial.py` — pass
- `tests/test_nova_creative_export_pipeline_gate.py` — pass
- `tests/test_nova_creative_walking_script_precedence.py` — pass

Aggregate for this repair set: **32 passed, 1 skipped** (plus honesty/final tests overlapping counts).

## 5. Media evidence

### Five-second preview (honest — does NOT pass genuine-walking acceptance)

- File: `/opt/cursor/artifacts/amicor-5s-presenter-preview-not-genuine-walk.mp4`
- Meta: `/opt/cursor/artifacts/amicor-5s-presenter-preview-META.json`
- Duration: **5.5s**, H.264 + AAC, captions + `getamicor.com` end card
- `acceptance_gate_genuine_walking`: **FAIL**
- Human frame review (`amicor-5s-frame-*.png`): plate body static across 0.5s/2.5s; captions advance; CTA present; STATIC PLATE PREVIEW label visible; no mouth overlay / edge stretch observed

### Thirty-second commercial acceptance

**Not passed.** Authorized free engine cannot produce genuine continuous full-body walking, facial performance, or true lip sync. A 30s free assemble would only be another preview-only MP4 and would incorrectly imply acceptance if presented as the commercial gate. Blocker: paid Kling/D-ID (or equivalent) with explicit owner credit approval.

## 6. Image / music / movie verification

| Area | Result |
|---|---|
| Image generate/edit/restore | Routes present; file-path validation exists; live OpenAI OFF without spend flags |
| Music / soundtrack / hip-hop / SFX / mix | Placeholder only — labeled in guardrails |
| Movie script/storyboard/assemble/MP4 | Partial — durable projects + FFmpeg assemble work; photoreal continuity blocked without paid motion |
| BHM 2027 | Internal template + seed routes; `publish=false` |

## 7. Branch reconciliation / PR #698

- **PR #698** bases on `fix/creative-studio-restore-page-20261031`, is **mergeable_state=dirty**, and **mixes `website/` rebrand with backend**. Owner already required backend-only Render vehicle → **PR #699** (merged into the fix branch).
- Correct Creative Studio production lineage for this repair: **`fix/creative-studio-restore-page-20261031`**.
- `main` and `feature/studio-landscape-film-assembly-20261110` diverge; do **not** blind-merge.
- This repair PR contains **no `website/` publish changes**.

## 8. Deployment / rollback

- **Deploy blocked** until owner merges this repair and explicitly authorizes Render deploy of `amicor-health-isf` to the fix-branch tip including this commit.
- Rollback: revert this PR / redeploy previous tip `90c75a42` on `fix/creative-studio-restore-page-20261031`.
- No token rotation, no new infra, no LIVE Stripe, no public website publication performed.

## 9. Remaining blockers (exact)

1. **Genuine photoreal walking acceptance (billable path implemented, not yet fired):**
   - Models: `fal-ai/kling-video/v3/pro/image-to-video` (`start_image_url`) + `fal-ai/kling-video/lipsync/audio-to-video`
   - `FAL_KEY` present in agent env; live fal balance **cannot_verify** via API; owner-reported balance env unset
   - Live flags `NOVA_CREATIVE_VIDEO_LIVE_ENABLED` / `NOVA_CREATIVE_KLING_LIVE_ENABLED` are **OFF**
   - Hard gate requires explicit `NOVA_CREATIVE_GENUINE_MOTION_BUDGET_USD` (or request `budget_ceiling_usd`)
   - Planning estimate (~published fal rates): **~$0.68 for 5s proof** (I2V $0.56 + lipsync ~$0.12); **~$4.08 for 6×5s commercial segments** I2V+lipsync; **~$4.76 total** for proof+30s path
   - No billable fal job submitted yet — waiting on owner dollar ceiling + live flag authorization. No credit purchase/top-up performed.
2. **Music/soundtrack/hip-hop/SFX/mastering** not implemented.
3. **PR #698** remains non-mergeable as a website+backend mix; keep website publish on trademark HOLD.
4. Production Genova photoreal still inventory on live media disk should be confirmed before live Kling smoke.

## 10. Non-claims

This report does **not** claim:

- genuine full-body walking commercial acceptance
- lip-synchronized photoreal facial performance
- music production readiness
- public website publication
- Creative Studio sales activation
