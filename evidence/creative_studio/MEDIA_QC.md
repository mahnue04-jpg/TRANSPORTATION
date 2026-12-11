# Creative Studio Media QC

QC date: 2026-12-11 (media-qc worker `cursor/media-qc-worker-266f`)  
Tool: system `ffprobe` + `ffmpeg` frame extracts  
LIVE paid providers: **OFF** (no Kling/fal/D-ID/Runway submissions)  
Canonical probe: `evidence/creative_studio/productions/qc_probe.json`  
Extended probe (aliases): `evidence/creative_studio/productions/qc_probe_all.json`  
QC frames: `evidence/creative_studio/screenshots/media_qc/`

## Four acceptance MP4s (canonical)

| ID | Path | Duration | Resolution | Video | Audio | Size | Playable |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A Short movie | `evidence/creative_studio/productions/A_short_movie.mp4` | 33.567s | 720×1280 | h264 | aac (24 kHz mono) | 1.28 MB | **PASS** |
| B Cartoon | `evidence/creative_studio/productions/B_cartoon.mp4` | 18.209s | 720×1280 | h264 | aac (24 kHz mono) | 2.72 MB | **PASS** |
| C AMICOR 30s | `evidence/creative_studio/productions/C_amicor_commercial_30s.mp4` | 30.000s | 720×1280 | h264 | aac (24 kHz mono) | 9.46 MB | **PASS** |
| D Drama pilot | `evidence/creative_studio/productions/D_drama_pilot.mp4` | 21.881s | 720×1280 | h264 | aac (24 kHz mono) | 1.69 MB | **PASS** |

QC checklist (all four): `has_video`, `has_audio`, H.264/AAC, duration &gt; 0, size &gt; 1 KiB → **PASS**.  
Commercial duration gate 28–32s for C: **PASS** (30.000s) — **re-rendered with prepared Genova studio plate**.

## Supporting continuity check (D)

| Artifact | Duration | Resolution | Codecs | Result |
| --- | --- | --- | --- | --- |
| `D_drama_episode2_profile_reuse.mp4` | 19.860s | 720×1280 | h264/aac | **PASS** — reuses `drama_character_profiles.json` (Maya/Eli) |
| `drama_character_profiles.json` | — | — | schema `nova_local_drama_character_profiles_v1` | Profile reuse verified |

## Alias MP4s on disk (QC only; not regenerated)

Parallel-named siblings also probe clean; left in place for cross-agent path compatibility:

| Alias | Duration | Resolution | Playable |
| --- | --- | --- | --- |
| `short_movie_harbor_lights.mp4` | 25.292s | 1280×720 | **PASS** |
| `cartoon_pixel_park.mp4` | 23.952s | 1080×1080 | **PASS** |
| `amicor_commercial_30s.mp4` | 30.000s | 720×1280 | **PASS** (28–32s gate) — older alias; canonical is `C_amicor_*` |
| `drama_pilot_midnight_envelope.mp4` | 26.250s | 1280×720 | **PASS** |

## Honesty / pipeline labels

| ID | Engine | Label |
| --- | --- | --- |
| A | Local Pillow + ffmpeg + edge-tts/espeak | `LOCAL_SYNTHETIC` multi-scene short movie |
| B | Local Pillow + ffmpeg + edge-tts/espeak | `LOCAL_SYNTHETIC` cartoon short |
| C | `walking_presenter.render_walking_commercial_30s` | `local_walking_commercial_30s`; engine `visual_mode=genova_photoreal_plate` (plate path engaged); **honesty:** prepared studio plate + local walk-illusion — **not** paid photoreal Genova capture; CTA `getamicor.com/nova-today` |
| D | `drama.parse_plan` + `local_drama_render` | `local_drama_illustrated`; **not** Kling/fal/D-ID/Runway |

### Genova plate

- Plate: `evidence/creative_studio/genova/genova_presenter_plate_720x1280.png` (720×1280 portrait; face in upper third)
- QC: `evidence/creative_studio/genova/GENOVA_PLATE_QC.md`
- Plate license: **unknown / prep** (not GREEN commercial likeness)
- Render used existing local `C_amicor_commercial_30s.wav` (narration engine flagged AMBER for saved audio; zero paid spend)

## Audio sync notes (C re-render)

| Metric | Value | Note |
| --- | --- | --- |
| Narration duration | 15.120s | Speech ends early; video pads to 30.000s |
| Onset lag | −0.0003s | Speech start vs mouth envelope |
| Mouth↔RMS lag | 0.0s | Envelope locked to RMS |
| Mean abs word lag | 0.0861s | Within soft tolerance |
| Max abs word lag | 0.667s | Late-caption tail / pad region |
| `caption_alignment_ok` | true | Burned captions track cue windows |
| `lip_sync_verified` | false | Local plate phoneme overlay — not cinematic lipsync |
| AV timing blockers | word-lag / scene-window / energy heuristics | Expected for local walk-illusion + padded 30s hold; **not** paid avatar sync |

## Local vs cinematic gap table

| Capability | Local acceptance path (this run) | Cinematic / paid path (gated) |
| --- | --- | --- |
| Presenter still | Prepared studio plate (Pillow) | Owner-approved photoreal Genova capture + license GREEN |
| Motion | Walk-illusion bob/stride on still plate | Kling / fal motion or D-ID talking head |
| Lip sync | Phoneme + RMS mouth overlay | Provider lipsync / avatar |
| Office / set realism | Illustrated studio gradient backdrop | Shot or generative photoreal set |
| Cost | **$0** paid provider spend | Requires owner cost approval (`OWNER_COST_APPROVAL_REQUEST.md`) |
| Claim language | Local walk-illusion commercial | Photoreal Genova talent / paid synthesis |

## QC frames extracted

| Source | Timestamps | Paths |
| --- | --- | --- |
| C commercial | 2s / 15s / 28s | `screenshots/media_qc/C_amicor_t2s.png`, `…_t15s.png`, `…_t28s.png` |
| A / B / D / ep2 | mid-frame | `A_short_movie_mid.png`, `B_cartoon_mid.png`, `D_drama_pilot_mid.png`, `D_drama_episode2_mid.png` |
| Plate reference | — | `screenshots/media_qc/genova_presenter_plate_720x1280.png` |

## Paid spend

**None.** LIVE stayed OFF. Optional photoreal upgrade estimates remain under **hold spend** in `OWNER_COST_APPROVAL_REQUEST.md`.
