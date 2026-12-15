# AMICOR Creative Studio — Issue #700 engineering correction report

**Date:** 2026-12-15 (America/Chicago)  
**Company:** AMICOR HEALTH ISF LLC  
**Branch:** `cursor/creative-studio-genuine-motion-repair-9ccd`  
**Base lineage:** `fix/creative-studio-restore-page-20261031` (production Creative Studio tip; PR #699 already merged)  
**Reference:** GitHub Issue #700; PR #701

## 1. Root-cause analysis

The free local “walking presenter” path in `walking_presenter.py` was a **plate-walk illusion**:

1. A Genova still was translated each frame with `x_shift` / `y_shift`.
2. Missing edge pixels were filled by **stretching 1px border strips**, which shook the background and deformed edges.
3. An **ellipse mouth overlay** was drawn from a phoneme/RMS envelope and labeled as lip sync.
4. Metadata incorrectly certified success: `full_body_walking=true`, `lip_sync=true`, while `true_ai_motion_synthesis=false` and `motion_engine=local_plate_walk_illusion`.

That matches owner-reported shaking backgrounds and absence of genuine walking.

## 2. Authorized motion inventory

| Capability | Status | Spend |
|---|---|---|
| Static Genova plate + edge-tts + captions | Implemented (preview only) | Free |
| Illustrated stick-figure preview | Implemented (explicitly labeled) | Free |
| Local Ken Burns / FFmpeg scene fallback | Implemented (not genuine motion) | Free |
| OpenAI image generate/edit/restore | Routes exist; live OFF by default | Spend-gated |
| Runway video | Credential **missing** in this agent env | N/A |
| D-ID talking presenter | Credential **missing** in this agent env | N/A |
| Kling / fal image-to-video + lipsync | **`FAL_KEY` present; live 5s proof succeeded** | Existing credits |
| Music / hip-hop / SFX / mix / master | **Not implemented** (`music_mood_note` text only) | N/A |
| Movie planning + durable assemble | Partial (script/storyboard/FFmpeg export) | Free planning; photoreal motion via Kling |

## 3. Code corrections implemented

### Part A — Honest local preview
- Removed whole-image plate translation, edge stretch, and artificial mouth overlays for photoreal plates.
- Honest metadata: `full_body_walking=false`, `lip_sync=false`, `true_ai_motion_synthesis=false`, `preview_only=true`, `acceptance_gate_genuine_walking=FAIL`.
- BHM February 2027 reusable internal project skeleton. No public publish.
- Display name **AMICOR Creative Studio** preserved; sales remain disabled.

### Part B — Genuine motion pipeline
- Kling v3 Pro I2V (`start_image_url`) + Kling lipsync (`audio-to-video`).
- Durable resume tokens; progress jobs; hard dollar budget gate; **no credit purchase/top-up**.
- `allow_existing_credits` session activation (temporary live flags; restored after job).
- Remote fal CDN URL handed to lipsync (avoids local data-URI size traps).
- Routes: status, estimate, `assemble/genuine-walking-proof`, `assemble/genuine-walking-commercial-30s`.
- Absolute local plate paths accepted for agent/owner tooling.

## 4. Provider / credentials / rights verification

| Provider | Credential | Compatibility | Commercial rights note |
|---|---|---|---|
| fal Kling v3 Pro + lipsync | `FAL_KEY` present (len 72); models API **200** | Live I2V + lipsync confirmed | fal model pages mark Kling via fal as **commercial use**; fal ToS: customer owns input; output use must be lawful / non-infringing. Kling direct ToS are stricter — use via **fal partner path** for this internal studio work. |
| Runway | Missing | Not used | — |
| D-ID | Missing | Not used | — |
| edge-tts JennyNeural | Available | Used for narration | Free TTS for internal proofs |
| fal balance | cannot_verify via usage API (403) | Existing credits funded 5s proof (~$0.68 planning) | No top-up performed |

## 5. Automated tests

- `tests/test_nova_creative_genuine_motion.py` — pass (budget gate, estimates, 30s dry-run)
- `tests/test_nova_creative_issue_700_motion_honesty.py` — pass
- Prior Issue #351 / final completion / offline / export suites remain green from earlier pass on this branch

## 6. Media evidence

### Five-second genuine walking proof — PLAYABLE

- File: `/opt/cursor/artifacts/amicor-5s-genuine-kling-walking.mp4`
- Meta: `/opt/cursor/artifacts/amicor-5s-genuine-kling-META.json`
- Duration: **~4.97s**, 1760×1168, H.264 + AAC, **~7.1 MB**
- Estimated spend: **$0.68** planning (ceiling $1.00); `purchases_credits=false`
- Models: `fal-ai/kling-video/v3/pro/image-to-video` + `fal-ai/kling-video/lipsync/audio-to-video`
- Frame review (`amicor-5s-genuine-frame-0p5s/2s/4s.png`):
  - **0.5s:** standing, hands clasped, mouth slightly open
  - **2.0s:** mid-stride walking toward camera, arms free
  - **4.0s:** continued gait, broader smile / open mouth
  - Background office remains stable; identity (navy suit / Genova) consistent
- Automated validation: `ok=true` (duration, h264, aac, has video+audio)
- `true_ai_motion_synthesis=true`; owner visual review still required before any publish (publish remains off)
- Automated videoReview / watchVideo models were **usage-limited** in this agent; acceptance relies on playable MP4 + multi-frame pose change + AAC track

### Thirty-second genuine commercial — PLAYABLE

- File: `/opt/cursor/artifacts/amicor-30s-genuine-kling-commercial.mp4`
- Meta: `/opt/cursor/artifacts/amicor-30s-genuine-kling-META.json`
- Duration: **~29.82s**, 1760×1168, H.264 + AAC, **~65.7 MB**
- Assembly: **6×5s** Kling v3 I2V + lipsync segments, ffmpeg concat
- Estimated spend: **$4.08** planning under **$5.00** ceiling; `purchases_credits=false`
- Validation: `ok=true` (duration 25–40s, h264, aac, video+audio)
- Frame samples (`amicor-30s-genuine-frame-{2,8,14,20,27}s.png`): mid-stride walking and speaking mouth poses with stable office background and consistent Genova navy-suit identity across the timeline
- Note: each 5s segment restarts from the Genova plate (expected for I2V), so gait is continuous within segments with brief pose resets at cuts — still true AI motion synthesis, not plate illusion

## 7. Branch reconciliation / PR #698

- **PR #698** remains a website+backend mix (`mergeable_state=dirty`) — out of scope.
- This repair PR contains **no `website/` publish changes**.
- Growth Agent, Enterprise Dashboard, Stripe, auth, and existing media paths preserved.

## 8. Deployment / rollback

- Deploy of live flags on Render is **optional** for owner-driven runs; agent used session `allow_existing_credits` activation.
- Rollback: revert this PR / redeploy previous tip on `fix/creative-studio-restore-page-20261031`.
- No token rotation, no LIVE Stripe, no public website publication.

## 9. Owner $5 authorization close-out (2026-12-15 America/Chicago)

- Owner (Saye) authorized **maximum one-time $5.00** for controlled Kling live testing (PR #701 comment).
- Controlled run already completed under that ceiling using existing fal credits (**no top-up**):
  - 5s proof ~**$0.68** + 30s commercial ~**$4.08** = cumulative planning **~$4.76** (remaining ~$0.24)
  - Fal balance API still cannot_verify; jobs completed without HTTP 402
- **Billable generation DISABLED after test** in this agent session (`NOVA_CREATIVE_VIDEO_LIVE_ENABLED=false`, `NOVA_CREATIVE_KLING_LIVE_ENABLED=false`). Code restores session flags after `allow_existing_credits` jobs. Cumulative spend ledger added (`NOVA_CREATIVE_GENUINE_MOTION_SPENT_USD`).
- Mobile downloads (faststart H.264/AAC):
  - `amicor-5s-genuine-kling-walking-mobile.mp4` (~1.1 MB)
  - `amicor-30s-genuine-kling-commercial-mobile.mp4` (~5.5 MB)
- Expenditure ledger: `/opt/cursor/artifacts/amicor-owner-auth-5usd-expenditure-2026-12-15.json`
- **Render:** service `amicor-health-isf` / host `amicor-health-isf-py.onrender.com`; promote from base `fix/creative-studio-restore-page-20261031` after merge via **Manual Deploy**. Do **not** leave Kling live flags ON in Render. Agent has no Render API key.
- Growth Agent / Enterprise / Stripe / auth / existing media preserved. No sales, no public publish.

## 10. Remaining items

1. Music/soundtrack/hip-hop/SFX/mastering still not implemented.
2. Creative Studio remains **internal-use only** — no sales, no public publishing.
3. Owner Manual Deploy of merged tip to `amicor-health-isf` with live flags kept OFF unless a new controlled authorization is issued.

## 11. Non-claims

This report does **not** claim:

- public website publication
- Creative Studio sales activation
- music production readiness
- production Render live-flag permanent enablement (session-only for agent smoke; disabled after test)
- exact fal invoice line-items (API cannot_verify; planning rates used)
- zero cut-seam gait continuity across all 30s (6 plate-restarted segments by design)
