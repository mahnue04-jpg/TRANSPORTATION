# Creative Studio Media QC

QC date: 2026-12-11  
Tool: system `ffprobe`  
LIVE paid providers: **OFF** (no Kling/fal/D-ID/Runway submissions)  
Raw probe: `evidence/creative_studio/productions/qc_probe.json`

## Four acceptance MP4s

| ID | Path | Duration | Resolution | Video | Audio | Size | Playable |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A Short movie | `evidence/creative_studio/productions/A_short_movie.mp4` | 33.567s | 720×1280 | h264 | aac (24 kHz mono) | 1.28 MB | **PASS** |
| B Cartoon | `evidence/creative_studio/productions/B_cartoon.mp4` | 18.209s | 720×1280 | h264 | aac (24 kHz mono) | 2.72 MB | **PASS** |
| C AMICOR 30s | `evidence/creative_studio/productions/C_amicor_commercial_30s.mp4` | 30.000s | 720×1280 | h264 | aac (24 kHz mono) | 3.82 MB | **PASS** |
| D Drama pilot | `evidence/creative_studio/productions/D_drama_pilot.mp4` | 21.881s | 720×1280 | h264 | aac (24 kHz mono) | 1.69 MB | **PASS** |

All four: `has_video=true`, `has_audio=true`, H.264/AAC, non-trivial file size.

## Supporting continuity check (D)

| Artifact | Result |
| --- | --- |
| `D_drama_episode2_profile_reuse.mp4` | Rendered (~19.86s) reusing `drama_character_profiles.json` cast (Maya/Eli voices + descriptions) |
| `drama_character_profiles.json` | Schema `nova_local_drama_character_profiles_v1`; profile reuse verified in production script |

## Honesty / pipeline labels

| ID | Engine | Label |
| --- | --- | --- |
| A | Local Pillow + ffmpeg + edge-tts/espeak | `LOCAL_SYNTHETIC` multi-scene short movie (dialogue, transitions, credits) |
| B | Local Pillow + ffmpeg + edge-tts/espeak | `LOCAL_SYNTHETIC` cartoon short |
| C | `walking_presenter.render_walking_commercial_30s` | `local_walking_commercial_30s`; visual_mode `illustrated_fallback` (no approved Genova still); CTA `getamicor.com/nova-today`; lip-motion from narration energy; **not** paid provider media |
| D | `drama.parse_plan` + `local_drama_render` | `local_drama_illustrated`; free local voices; **not** Kling/fal/D-ID/Runway |

## Defects fixed during this run

1. **edge-tts voice dropouts** — production + local drama synthesize paths retry alternate free voices, then fall back to `espeak-ng` (still unpaid / non-LIVE).
2. **Commercial narration overrun** — storyboard full pack measured ~36.7s; acceptance commercial uses a timed ~30s script so `render_walking_commercial_30s` encodes without truncating speech.
3. Worktree venv `.venv-studio` holds Pillow / imageio-ffmpeg / edge-tts; system ffmpeg/ffprobe/espeak-ng used.

## Paid spend

**None.** `FAL_KEY` may be present in the environment; LIVE flags stayed OFF. No `OWNER_COST_APPROVAL_REQUEST.md` required for this local slice (photoreal Genova still was not available; illustrated local path used and labeled).
