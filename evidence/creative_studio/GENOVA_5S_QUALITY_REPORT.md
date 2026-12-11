# Genova 5s photoreal test — execution & quality report

**Authorized max:** $1.00  
**Booked spend:** **$0.4231**  
**LIVE customer payments:** OFF  
**Procedural substitute used for featured output:** **No**

## Provider execution

| Step | Provider / model | Result | Booked USD |
| --- | --- | --- | --- |
| Photoreal still | `fal-ai/flux/schnell` | GENERATED (768×1344 PNG) | 0.0031 |
| Image-to-video 5s | `fal-ai/kling-video/v2.5-turbo/pro/image-to-video` | GENERATED | 0.35 |
| Lip sync | `fal-ai/kling-video/lipsync/audio-to-video` | GENERATED | 0.07 |
| Narration | edge-tts (free) | GENERATED | 0.00 |
| **Total** | | | **0.4231** |

Pre-submit I2V pricing reconfirmed at **$0.35** ($0.07/sec × 5). Hard cap enforced via spend ledger; remaining **$0.5769**.

Playable output: `evidence/creative_studio/productions/genova_5s_photoreal_lipsync.mp4`  
(~5s, H.264 + AAC, 1088×1904)

## Quality observations (visual review of frames)

| Criterion | Assessment |
| --- | --- |
| Realistic AA female presenter | Pass — photoreal subject, not geometric |
| Professional navy attire | Pass — navy blazer/trousers, light blouse |
| Modern executive office | Pass — glass offices, wood floor, soft light |
| Full-body / near full-body framing | Partial — mid-thigh / knee-up framing (not head-to-toe shoes) |
| Natural walking / gestures | Pass — gait and arm swing visible across frames |
| Facial consistency | Pass — same identity across still and frames |
| Facial movement | Pass — expression changes; mouth opens while speaking |
| Lip sync | Pass with limits — Kling lipsync applied with edge-tts narration; not broadcast ADR-grade |
| Professional lighting / camera | Pass — shallow DOF, cinematic look |

## Remaining limitations

1. Framing is strong medium-full, not always shoes-visible head-to-toe.  
2. Lipsync used free edge-tts; emotional delivery is limited vs premium voice.  
3. Private S3 archive was unavailable in this agent host; MP4s saved to Creative Studio media + evidence (provider generation still real).  
4. Fal invoice may differ slightly from booked lipsync units.  
5. **30s commercial not started** — requires separate owner approval.

## Software vs media

| Track | Status |
| --- | --- |
| Software / gates / LIVE-off | Intact |
| Professional media proof (5s) | Delivered under $1 |
| Full five-production cinematic replacement | Not authorized yet |
