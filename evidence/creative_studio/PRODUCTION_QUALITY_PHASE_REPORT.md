# Creative Studio — Production Quality, Sync & Image Capabilities

**Deployment posture:** Controlled staging-ready code on feature branch. **LIVE Stripe disabled.** No new paid provider spend in this phase ($0.00).

## Features implemented

### Phase 1 — Video production corrections
- Durable production pipeline: script → pronunciation → voice → audio QC → alignment → (gated) video → lipsync → captions → final QC → owner export
- Audio quality gates: missing audio, silence tails, repeated words, incomplete sentences, mid-word scene cuts
- Brand pronunciation + master narration reuse; captions never show phonetics
- Lip-sync strategy enforcement: speech-length clips; silence mouth motion = reject
- Checkpoint persistence, resume, retries, clear error codes — never marks defective media as success

### Phase 2 — Image capabilities
- **Original Preservation Mode** photo restore (local Pillow): denoise, sharpen, contrast/color, Lanczos upscale, optional synthetic tint only with permission; originals preserved separately; no face rebuild
- **Image Studio** facade: capability catalog, cost estimates, local brand poster, simple white BG remove; paid gen refused without LIVE + spend
- **Video Studio** capability surface wired to existing engines (15/30/60/+ plans)

### Phase 3 — Intelligent engine
- Provider-independent registry selecting free/local engines by default; paid engines flagged

### Phase 4 — Dashboard
- Studio mode nav + sections: Create Images, Restore Photos, Edit Photos, Create Videos, Voice Studio, Lip-Sync Studio, Caption Editor, Commercial Studio, Project Library, Quality Inspection, Production History, Cost and Usage — linked to Nova Home/Work

### Phase 5 — Verification
- Automated tests for pipeline, restore, registry, LIVE guards
- Sample renders under `evidence/creative_studio/phase_quality_samples/`
- Full commercial photoreal regen **not** submitted (awaiting owner pronunciation + short sync proof approval from prior phase)

## Files modified / added

**Added:** `audio_quality.py`, `production_pipeline.py`, `photo_restore.py`, `image_studio.py`, `provider_registry.py`, `video_studio.py`, `test_nova_creative_production_quality.py`, evidence samples + this report  
**Updated:** `router.py`, `static/nova-creative/index.html`, `static/nova-creative/creative.js`

## Tests

| Suite | Result |
|---|---|
| `test_nova_creative_production_quality.py` | passed |
| `test_nova_creative_professional_av_engine.py` | passed |
| `test_av_sync_pipeline.py` | passed |
| **Combined** | **29 passed** |

## Samples
- Photo restore before/after + preserved original
- Local brand poster
- Pipeline audio-gate job (`awaiting_video_authorization`, audio QC + captions passed, `production_success=false` until video QC + owner export)

## Remaining blockers
1. Owner pronunciation + voice approval (prior auditions)
2. Paid short Genova lipsync proof authorization (Option A $0.014 / B ~$0.574)
3. Phoneme/viseme stream (edge-tts lacks; Azure gated)
4. Kling unsuitable as sole continuous walk-and-talk
5. Paid text-to-image / advanced edit providers not LIVE
6. Photo restore is non-generative enhancement — not commercial “AI reconstruct” class

## Estimated costs (not authorized)
| Item | USD |
|---|---|
| This phase implementation/tests/samples | 0.00 |
| Short sync proof Option A / B | 0.014 / ~0.574 |
| Full 30s photoreal regen | blocked until short proof |

## Owner approvals required
1. Pronunciation variant + voice profile  
2. Short paid sync proof (A or B)  
3. Any LIVE image/video/voice flag enablement  
4. LIVE Stripe (still dual-gated OFF)  
5. Full commercial remake after proof passes watch-and-listen  

## Staging
Code is on `cursor/creative-studio-acceptance-266f`. Use existing staging smoke scripts before production promote. Do not enable public commercial sales without owner authorization.
