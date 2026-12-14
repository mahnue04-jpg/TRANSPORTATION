# AMICOR Nova Creative Studio — Production Completion Evidence

**Date:** 2026-12-14 (America/Chicago)  
**Branch:** `cursor/nova-creative-production-complete-3528`  
**Production host:** `https://amicor-health-isf-py.onrender.com`  
**Production branch (do not replace with main via PR #413):** `fix/creative-studio-restore-page-20261031`  
**Constraints honored:** no paid generation, no token rotation, no new infra, no unauthorized publishing, Growth Agent preserved.

## Production inspection (before code changes)

| Check | Result |
|---|---|
| `GET /nova/creative` | HTTP 200 |
| Genova plate `nova-c4edd02f88a04f7081a79a18fd98a935.png` | HTTP 200 at `/media/nova-creative/...` |
| Creative API unauthenticated | HTTP 401 (expected) |
| Draft PR #413 | Inspected; **do not blind-merge into `main`** (main still regresses Creative) |
| Growth Enterprise self-check | `connected=true`, `operations_linked=true`, `bidirectional=true`, token fp `2a35e0522b99` |

## P1 — Defect fixes shipped on this branch

| Defect | Fix |
|---|---|
| Voice cutoff / premature audio end | TTS sized to CTA window (rate candidates + word trim); mux uses `apad`/`atrim` to full target; ship gate fails if `raw_narration_seconds` exceeds video (`speech_truncated`) |
| Caption loop after speech | Burned-in caption fallback no longer returns `cues[0]` after last cue |
| AMICOR pronunciation | TTS uses `AH-mih-kor`; captions keep `AMICOR`; `pronunciation_amicor_ok` gate |
| Presenter identity | Uses production Genova plate (`nova-c4edd…png`); visual_mode `genova_photoreal_plate` |
| Full playback through final frame | Target timeline fixed at 30.0s; padded audio matches video; CTA `getamicor.com/nova-today` |

Also: system `ffmpeg` fallback when `imageio_ffmpeg` is missing (`walking_presenter.py`, `presenter_media.py`); export pipeline gate requires `pipeline_ok`.

## P4 — 30s acceptance commercial (local free render)

**Artifact:** `/opt/cursor/artifacts/amicor-creative-studio-30s-acceptance.mp4`  
**Plate source:** production Genova still (copied locally for render only; not committed).

| Metric | Value |
|---|---|
| Duration | 30.0s |
| Raw narration | 26.42s (fits before CTA) |
| A/V delta | −0.037s |
| `pipeline_ok` | true |
| `speech_complete` / `speech_truncated` | true / false |
| `pronunciation_amicor_ok` | true |
| `captions_ok` | true |
| `visual_mode` | `genova_photoreal_plate` |
| CTA | `getamicor.com/nova-today` |
| Resolution / fps | 720×1280 @ 12fps |

Frame checks: captions show brand spelling during speech; blank after ~26s (no loop); CTA banner at ~29s; Genova identity (navy suit, white blouse, wavy hair, complexion) preserved across frames.

## P2 — Capability validation (code + free live probes)

| Capability | Status | Notes |
|---|---|---|
| Generative AI video | PASS (local) / gated (Kling/fal) | Walking commercial free; paid motion needs owner-approved credits |
| Image generate / edit | PASS (gated) | Routes live; spend behind live flags + budget confirm |
| Photo restore | PASS (gated) | `mode=restore` on image-edit |
| 15 / 30 / 60s exports | PARTIAL | Duration targets + export bands exist; dedicated free walking assemble is 30s-centric |
| Mobile / desktop UI | PASS | `/nova/creative` 200; responsive CSS. Caveat: trailing slash `/nova/creative/` serves wrong shell |
| Secure project/media | PARTIAL | API owner-auth; media files publicly fetchable by known URL (existing design) |

## P3 — Enterprise integration

| Check | Status |
|---|---|
| Growth director plan import | PASS (code + unit tests) |
| Central Intelligence assignment import | PASS (code + unit tests) |
| Owner approval / publish gates | PASS (`owner_review_required`, `publish_ready=false` until owner) |
| Growth ↔ Enterprise ops link | PASS live self-check (`operations_linked`, `bidirectional`) |
| Creative job detail on Enterprise Dashboard | PARTIAL — Growth ops report intact; Creative-specific job rows are project-scoped, not a separate dashboard product strip |

## Regression tests (this cycle)

```
pytest tests/test_nova_creative_pipeline_verify.py \
       tests/test_nova_creative_export_pipeline_gate.py \
       tests/test_nova_creative_av_sync_helpers.py \
       tests/test_presenter_media.py \
       tests/test_nova_creative_director_growth_plan.py \
       tests/test_nova_creative_central_assignment.py \
       tests/test_nova_creative_caption_fallback.py
```

Result: **passed** (28+ on prior run; caption fallback tests added).

## Remaining blockers (commercial readiness)

1. **True photoreal lip re-synthesis / walking motion** still needs owner-approved Kling/D-ID (or equivalent) credits. Local engine = Genova still + walk illusion + phoneme mouth overlay (not provider face re-animation).
2. **Deploy path:** merge this branch into production Creative branch (`fix/creative-studio-restore-page-20261031`) via Manual Deploy — **do not** merge draft PR #413 into `main` as a substitute.
3. **15s / 60s walking assemble** are planning/export bands; only 30s walking commercial is the free local assemble path.
4. **Trailing slash** `/nova/creative/` serves the wrong SPA shell (pre-existing).
5. **Owner-gated live image/video spend** remains off until explicitly approved.

## Commercial readiness verdict

**Prepare-only READY for owner review** on the local 30s Genova walking commercial (audio complete, captions, pronunciation, CTA, identity plate, A/V ship gate).  
**Not publish-ready** without owner approval; **not** true paid talking-head motion until credits are authorized.
