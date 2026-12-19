# AMICOR Creative Studio — motion honesty execution (2026-12-19)

**Branch:** `cursor/creative-studio-motion-honesty-ec40`  
**Base:** `origin/main` (`a27616fd`)  
**Issues:** #700, #499  
**Scope:** development branch only. No production deploy, no paid generation, no credit purchase.

## Recovered state

- Local checkout started clean on `main`. No unfinished local edits.
- Genuine-motion code from PR #714 is already on `main`.
- Production `amicor-health-isf-py.onrender.com` is still on `deploy_commit=90c75a425186` / `fix/creative-studio-restore-page-20261031` and still labels the free assemble as walking + phoneme lip sync.
- Historical genuine Kling MP4s from 2026-12-15 are not on this VM, Dropbox, Google Drive, or production static.

## Code corrections

- Illustrated preview is a still figure: no walk cycle, bob, or lateral drift.
- Local scene fallback no longer uses Ken Burns zoom.
- Offline montage no longer pans title cards.
- UI copy no longer calls free assemble a walking talking commercial or walking presenter proof.
- Preview metadata keeps `lip_sync=false`, `full_body_walking=false`, `true_ai_motion_synthesis=false`, `preview_only=true`.

## Motion-resource inventory (no spend)

| Resource | Result |
|---|---|
| `FAL_KEY` | Present (length 72). Catalog GET `https://api.fal.ai/v1/models` returned 200. |
| Kling v3 I2V / lipsync model pages | HTTP 200 |
| Runway / D-ID keys | Absent |
| Live flags / dollar ceiling | OFF / unset |
| Fal balance | cannot_verify |
| Billable allowed | false |
| Credits purchased | no |

A new genuine five-second Kling sample was **not** submitted. Existing credentials are not authorization to spend, and this directive authorizes $0 additional spend.

## Local preview media (not genuine motion)

These files prove the corrected free path: stable background, narration, captions, H.264/AAC. They are illustrated still previews.

| Sample | Duration | Codecs | SHA-256 |
|---|---|---|---|
| 5s preview | 5.000s | H.264 720x1280 + AAC | `9134bb3e858ec76557768cb30fef06b69a3085b5e49053b2ce810d01f72c9631` |
| 30s preview | 30.000s | H.264 720x1280 + AAC | `6cde6b6990c65de1ab4d03a6ac9da6db4330f4299eeffa5891c4c9b75345bac0` |

Background corner pixels between sampled frames: max delta 0.

## Tests

- Creative Studio honesty / genuine-motion / 351 / final completion / internal / offline / export / 344 / studio / AV sync / Kling provider: **131 passed, 1 skipped**
- Persistence, download, Growth S2S, Enterprise financial, Stripe TEST verify, subscriptions, ops report: **128 passed, 1 skipped**

## Fail-closed commercial gates (review follow-up)

`commercial_slideshow=False` is no longer treated as motion proof. Export, commercial-complete, publication, and paid-order fulfillment now require `genuine_motion_certified()`:

- `true_ai_motion_synthesis=True`
- `preview_only` is not True
- static/legacy walking render modes rejected
- conflicting `preview_only=True` + genuine flags rejected
- legacy assets missing genuine flags fail closed

Behavioral coverage: `tests/test_nova_creative_fail_closed_commercial_gates.py`.

Genuine Kling metadata with explicit certification still opens `commercial_ready_candidate` / `production_ready` when the other export gates pass. Publish remains owner-held.

## Remaining blockers

1. Genuine 5s then 30s Kling motion requires owner-authorized live flags, an explicit dollar ceiling, and remaining fal credits. Not authorized here.
2. Production remains on the restoration tip until owner Manual Deploy. This agent did not deploy.
3. Owner visual review of any future genuine clip is still required.
4. Music / soundtrack mix remains unimplemented.
