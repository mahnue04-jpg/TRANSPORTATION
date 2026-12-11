# Creative Studio Media QC

QC date: 2026-12-11 (re-verified in worktree `TRANSPORTATION-creative-acceptance-5d47`)  
Tool: system `ffprobe`  
LIVE paid providers: **OFF** (no Kling/fal/D-ID/Runway submissions)  
Canonical probe: `evidence/creative_studio/productions/qc_probe.json`  
Extended probe (aliases): `evidence/creative_studio/productions/qc_probe_all.json`

## Four acceptance MP4s (canonical)

| ID | Path | Duration | Resolution | Video | Audio | Size | Playable |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A Short movie | `evidence/creative_studio/productions/A_short_movie.mp4` | 33.567s | 720×1280 | h264 | aac (24 kHz mono) | 1.28 MB | **PASS** |
| B Cartoon | `evidence/creative_studio/productions/B_cartoon.mp4` | 18.209s | 720×1280 | h264 | aac (24 kHz mono) | 2.72 MB | **PASS** |
| C AMICOR 30s | `evidence/creative_studio/productions/C_amicor_commercial_30s.mp4` | 30.000s | 720×1280 | h264 | aac (24 kHz mono) | 3.82 MB | **PASS** |
| D Drama pilot | `evidence/creative_studio/productions/D_drama_pilot.mp4` | 21.881s | 720×1280 | h264 | aac (24 kHz mono) | 1.69 MB | **PASS** |

QC checklist (all four): `has_video`, `has_audio`, H.264/AAC, duration &gt; 0, size &gt; 1 KiB → **PASS**.  
Commercial duration gate 28–32s for C: **PASS** (30.000s) — **commercial MP4 not overwritten**.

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
| `amicor_commercial_30s.mp4` | 30.000s | 720×1280 | **PASS** (28–32s gate) — not used to replace `C_amicor_commercial_30s.mp4` |
| `drama_pilot_midnight_envelope.mp4` | 26.250s | 1280×720 | **PASS** |

## Honesty / pipeline labels

| ID | Engine | Label |
| --- | --- | --- |
| A | Local Pillow + ffmpeg + edge-tts/espeak | `LOCAL_SYNTHETIC` multi-scene short movie |
| B | Local Pillow + ffmpeg + edge-tts/espeak | `LOCAL_SYNTHETIC` cartoon short |
| C | `walking_presenter.render_walking_commercial_30s` | `local_walking_commercial_30s`; `illustrated_fallback`; CTA `getamicor.com/nova-today`; **not** paid provider media |
| D | `drama.parse_plan` + `local_drama_render` | `local_drama_illustrated`; **not** Kling/fal/D-ID/Runway |

## QC gaps closed this pass

1. Re-probed all canonical + episode2 streams in the acceptance worktree.
2. Documented commercial 28–32s gate explicitly; confirmed no overwrite needed.
3. Added episode2 full codec/duration row.
4. Recorded alias MP4 QC without promoting them over canonical A/B/C/D names.
5. Linked provider runtime snapshot for matrix completion.

## Paid spend

**None.** LIVE stayed OFF. Optional photoreal upgrade estimates live in `OWNER_COST_APPROVAL_REQUEST.md` under **hold spend**.
