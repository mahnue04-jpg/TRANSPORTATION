# Genova 30s AMICOR commercial — execution & quality report

**Authorized additional max:** $8.00  
**Booked spend:** **$2.5231**  
**Remaining:** **$5.4769**  
**LIVE customer payments:** OFF  
**Procedural substitute used:** **No**  
**Movie / cartoon / drama paid spend:** **No**  
**Approved 5s proof preserved:** Yes (`genova_5s_photoreal_lipsync.mp4`)

## Provider pricing (reconfirmed before submit)

| Model | Unit price | Basis used |
| --- | --- | --- |
| `fal-ai/kling-video/v2.5-turbo/pro/image-to-video` | $0.07 / second | $0.35 × 6 shots |
| `fal-ai/kling-video/lipsync/audio-to-video` | $0.014 / unit | booked 5 units × 6 |
| `fal-ai/flux/schnell` | $0.003 / MP | full-body identity plate |

Hard $8 ceiling enforced by spend ledger before every paid POST.

## Itemized production costs

| Step | Model | Booked USD |
| --- | --- | --- |
| Full-body identity still | flux/schnell | 0.0031 |
| Kling I2V shots 1–6 | kling v2.5 turbo pro I2V | 2.10 |
| Kling lipsync shots 1–6 | kling lipsync A2V | 0.42 |
| Narration (edge-tts) | free | 0.00 |
| Vertical/horizontal assemble + captions | local ffmpeg | 0.00 |
| **Total** | | **2.5231** |

Horizontal derived from vertical by re-encode only (no second Kling generation).

## Deliverables

| Asset | Spec |
| --- | --- |
| Vertical MP4 | 1080×1920, ~30.0s, H.264 + AAC, captions burned, `getamicor.com` end card |
| Horizontal MP4 | 1920×1080, ~30.0s, derived from vertical |
| SRT | Six scene-timed caption cues (brand spelling) |
| Still | Full-body Genova identity plate with shoes visible |
| Evidence | Six I2V + six lipsync shot MP4s + execution JSON |

## Quality assessments

| Criterion | Assessment |
| --- | --- |
| Preserve Genova identity | Pass with note — navy attire, AA presenter, coily/curly dark hair, warm complexion locked via identity prompt + single plate; hair volume differs slightly from the 5s still (new full-body plate for shoes) |
| Full-body including shoes | **Pass** — head-to-toe framing with heels visible across QC frames |
| Walking / gestures | Pass — gait, pocketed hands, open greeting gesture visible |
| Facial expressions | Pass — smile and speaking expressions across scenes |
| Lip synchronization | Pass with limits — Kling lipsync on all six shots with edge-tts; usable commercial sync, not broadcast ADR |
| AMICOR / getamicor pronunciation | Pass — spoken `AH-mih-kor` / `get AH-mih-kor dot com`; captions keep brand spelling |
| Lighting / camera | Pass — executive office, shallow DOF, cinematic look |
| Captions + ending | Pass — burned captions; `getamicor.com` end card in final seconds |
| Character consistency across scenes | Pass — same plate-driven identity; minor pose/expression variation by design |

## Workflow verification (reusable Studio path)

| Step | Result |
| --- | --- |
| Prepare quote (`/cinematic/genova-30s-prepare`) | Ready; estimate ~$2.52 ≤ $8 |
| Identity plate | Generated via flux/schnell |
| Six-shot generation | Kling I2V controlled first-shot ($1/shot guard) |
| Scene lipsync | Kling lipsync per shot |
| Final assembly | Vertical concat + caption burn |
| Export V + H | Both MP4s |
| Playback probe | ffprobe OK (30s vertical / ~30s horizontal) |
| Secure download paths | Local evidence + private gallery |

## Remaining defects / limitations

1. Identity plate is a new full-body still (required for shoes); not a pixel-identical reuse of the mid-thigh 5s crop.
2. Edge-tts delivery is clear but not premium studio VO.
3. Shot-to-shot cuts are hard cuts (no cinematic dissolve package).
4. Horizontal is a blurred-backdrop reframe of vertical — correct for cost, not a second native landscape shoot.
5. Private S3 durable archive still unavailable on this host; evidence lives in Creative Studio media + gallery.
6. Fal invoice for lipsync units may differ slightly from booked 5 units/shot.

## Explicit non-actions

- No paid movie / cartoon / drama generation.
- LIVE customer payments remain disabled.
