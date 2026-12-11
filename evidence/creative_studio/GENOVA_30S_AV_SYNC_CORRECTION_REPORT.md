# Genova 30s — A/V synchronization correction report

**Owner verdict on prior cut:** NOT APPROVED  
**This remaster owner-approved:** **No** — pending owner review  
**Additional paid spend:** **$0.00**  
**Prior authorization remaining:** $5.4769 of $8.00  
**LIVE customer payments:** OFF  

## Root causes (inspected originals)

| Defect observed | Root cause |
| --- | --- |
| Captions ≠ spoken words / linger too long | Fixed 5s SRT slots (`0–5`, `5–10`, …) while speech often ended by ~1.8–4.2s |
| Freezes between portions | Assembly forced audio to 5.00s (`apad`/`atrim`) while lipsync video was ~4.97s → A/V length mismatch at concat cuts |
| Mouth moving in silence | Kling lipsync returned ~5s clips even when narration was 2.8–4.1s |
| Unnatural / desynced performance | Captions, audio pad, and lipsync windows were not driven by measured speech |

Evidence: per-shot narration durations 2.83–5.30s; rejected freeze PSNR ≥58 at five cut points (5.05/10.05/15.05/20.05/25.05).

## Engine fixes (permanent / reusable)

New module: `backend/app/core/nova/creative_studio/av_sync_pipeline.py`

Applies to future commercials, movies, cartoons, and drama assemblies:

1. Master narration timeline from scene WAVs  
2. Speech-bound measurement for caption + lipsync windows  
3. Hybrid scene mux: lipsync **only during speech**, motion-only afterward (no still-frame stretch)  
4. Equal A/V scene durations before concat  
5. Short crossfades; speech-timed SRT burn-in with smaller captions + end card  
6. Horizontal derived without provider re-generation  

Wired into cinematic customer workflow + `provider_commercial_assembly.assemble_synced_provider_scenes`.

## Regression tests

`backend/tests/test_av_sync_pipeline.py` — **9 passed**

Covers: silence-tail speech bounds, captions not filling fixed slots, master narration timeline, hybrid A/V alignment, reject misaligned scenes, hard-cut assemble, re-lipsync quote is prepare-only.

## Remaster results (existing assets only)

| Item | Result |
| --- | --- |
| Vertical synced | `genova_30s_commercial_vertical_SYNCED.mp4` (~29–30s with dissolves) |
| Horizontal synced | `genova_30s_commercial_horizontal_SYNCED.mp4` |
| Rejected preserved | `REJECTED_genova_30s_commercial_vertical.mp4` (+ gallery compare) |
| Freeze heuristic | Rejected **5/5** cut samples → corrected **1/5** |
| Caption timing | Speech-windowed (e.g. shot4 ~15.26–16.98s, not 15–20) |
| Identity | Genova navy / office / full-body plate preserved — no presenter replacement |
| Paid provider POSTs | **None** |

## Remaining limitations (honest)

1. Hybrid remaster **cannot** rewrite Kling mouth shapes inside the speech window — only limits lipsync to measured speech. True mouth/silence perfection may need paid re-lipsync.  
2. Soft dissolve shortens program slightly under 30.00s (crossfade).  
3. Edge-tts remaster improves pacing/pronunciation (`AH-mih-kor`) but is not premium studio VO.  
4. One cut may still show brief low-motion frames (freeze heuristic residual).

## If owner authorizes paid regeneration

| Work | Estimate |
| --- | --- |
| Re-lipsync 6 shots @ 5 units × $0.014 | **$0.42** |
| Optional I2V reshoot (only if continuity fails) | $0.35 × N shots |
| Fits remaining authorization | Yes ($5.4769 left) |

No paid request submitted.

## Acceptance status

Corrected vertical + horizontal published to private owner-review gallery with rejected compare and preserved 5s proof.  
**Not marked approved** until owner review.
