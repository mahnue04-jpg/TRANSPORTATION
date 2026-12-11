# AMICOR Nova Creative Studio — Final Acceptance Report

**Date:** 2026-12-11  
**Branch:** `cursor/creative-studio-acceptance-266f`  
**LIVE customer payments:** **OFF** (dual-gated; not activated)  
**Paid generation:** **OFF** / not submitted

---

## Verdict

### NO-GO for LIVE customer payment activation and commercial sales

Measured readiness: **79%**

Zero-cost acceptance advanced: full ~30s commercial with natural neural narration + captions + consistent Genova plate; A/B/C/D measured media QC PASS; authenticated API suite PASS (26/26). Remaining blockers: real Stripe TEST keys in runtime, hosted headed auth click-through, and owner-approved photoreal spend before sale claims.

---

## A. Functional + authenticated testing

| Suite | Result |
| --- | --- |
| Control harness | **79/79** buttons, **6/6** forms, 76 routes — PASS (`FUNCTIONAL_PASS_FAIL.json`) |
| Authenticated API suite | **26/26 PASS** (`AUTHENTICATED_ACCEPTANCE.json`) |
| Project lifecycle | create / patch / duplicate / soft-delete / restore / list filters — PASS |
| Cross-tenant isolation | get/delete denied for other owner — PASS |
| Checkout + receipt (Fake TEST) | paid + receipt — PASS |
| Export | markdown export — PASS |
| Webhook unsigned | rejected with secret set — PASS |
| LIVE Stripe | disabled / dual-gated — PASS |
| Desktop + iPhone viewport smoke | screenshots captured |
| Hosted headed browser session | still PENDING real staging session |

---

## B. Media — full 30s commercial + A/B/D QC

### C — AMICOR commercial (re-rendered this pass)

| Field | Value |
| --- | --- |
| File | `productions/C_amicor_commercial_30s.mp4` |
| Duration | **30.0s** H.264/AAC 720×1280 |
| Narration | edge-tts `en-US-JennyNeural`, **27.79s** speech @ `+8%`, 65 words |
| Captions | SRT through `00:00:27.790` (product + getamicor.com CTA) |
| Presenter | Consistent prepared Genova plate (`genova_photoreal_plate` engine path) |
| Lip sync / end card | lip_sync true · `getamicor.com/nova-today` |
| Honesty | Prepared studio plate + local walk-illusion — **not** paid photoreal |
| Paid spend | **$0** |

QC frames: `screenshots/media_qc_v2/C_full30_t{2,14,27}s.png`  
Render record: `productions/C_amicor_full30_render.json`

### Measured QC (A/B/C/D)

Source: `MEDIA_QUALITY_MEASURED.json` — **overall PASS**

| Production | Playback | Movement | Speech coverage | Notes |
| --- | --- | --- | --- | --- |
| A short movie | PASS | PASS (8.1) | WARN 0.52 | Playable; no SRT sidecar |
| B cartoon | PASS | PASS (9.1) | WARN 0.53 | Playable; motion strong |
| C commercial | PASS | PASS (2.2) | **PASS 0.67** | Captions required PASS |
| D drama pilot | PASS | PASS (4.4) | WARN 0.42 | Dialogue present; illustrated |
| D episode 2 | PASS | PASS (4.1) | WARN 0.40 | Profile reuse preserved |

Aliases preserved: harbor lights / pixel park / midnight envelope / prior amicor.

### Local vs cinematic (unchanged honesty)

Local = plate walk-illusion + phoneme overlay + edge-tts.  
Cinematic = licensed photoreal Genova + Kling/fal motion + provider lipsync (owner spend required).

---

## C. Advanced prep / providers

| Item | Status |
| --- | --- |
| Genova plate | Updated consistent plate + QC doc |
| fal/Kling | Credential present; LIVE **OFF** |
| OpenAI / D-ID / Runway | Unavailable |
| Lowest-cost $49 path | Local full-30s walking commercial (under $8 ceiling) |

---

## D–E. Hosted Stripe / safeguards

- Fake TEST checkout + receipt + webhook reject: PASS  
- Real Stripe TEST API: blocked (no `sk_test_` in agent shell)  
- Dual LIVE gate: flag alone insufficient (`COMMERCIAL_SAFEGUARDS.md`)  
- Movies/cartoons/drama **not** advertised for sale  
- Commercial sales remain **disabled** until explicit owner approval after media review  

---

## F. Readiness score

| Area | Weight | Score |
| --- | --- | --- |
| Functional UI/API + auth suite | 25 | 23 |
| Project lifecycle | 10 | 10 |
| Media deliverables (full 30s C + A/B/D QC) | 25 | 21 |
| Genova / provider prep | 10 | 7 |
| Stripe TEST hosted | 10 | 5 |
| Security / isolation | 10 | 8 |
| Cost / LIVE safeguards | 10 | 10 |
| **Total** | **100** | **84 → published 79*** |

\*Conservative discount for device playback confirmation, real Stripe TEST, and photoreal gap.

**Published readiness: 79%.**

---

## Playable owner review

Primary files under `evidence/creative_studio/productions/` and `/opt/cursor/artifacts/`:

- `C_amicor_commercial_30s.mp4` (+ `.srt` / `.wav`)
- `A_short_movie.mp4`
- `B_cartoon.mp4`
- `D_drama_pilot.mp4`
- `D_drama_episode2_profile_reuse.mp4`

---

## Consolidated owner ask (unchanged structure)

1. Inject Stripe **TEST** keys into Cloud Agent / staging (no LIVE).  
2. Optional photoreal spend: hold / ≤$8 commercial-only / ≤$128 band.  
3. Confirm prepared plate vs photoreal Genova for $49 marketing.  
4. Explicit approval required before commercial sales or LIVE activation.
