# AMICOR Nova Creative Studio — Voice / Lip-Sync / AV Engine Correction

**Status:** Engine corrections + free auditions complete. **No new full commercial.** LIVE Stripe remains disabled. No paid generation submitted.

## 1. Recovered previous commercial settings

| Field | Recovered value |
|---|---|
| Artifact | `evidence/creative_studio/productions/C_amicor_full30_render.json` |
| Audio | `C_amicor_commercial_30s.wav` (~27.79s) |
| Captions | Word-level timed SRT (`C_amicor_commercial_30s.srt`) |
| Voice | `en-US-JennyNeural` via **edge-tts** |
| Rate | **+8%** |
| Lip sync | Local waveform mouth aperture (not Kling) |
| Assembly | Single continuous narration + local walking commercial |
| End card | `getamicor.com/nova-today` |
| Pronunciation (edge path) | `AH-mih-kor` |
| Pronunciation (OpenAI/D-ID contract) | `AM ih core` |
| Honesty | Prepared Genova plate + local walk-illusion — **not** fal/Kling photoreal |

**60-second commercial:** Not found in current repos/evidence.

## 2. Root-cause analysis (rejected remaster)

1. Script forced into six ~5s slots instead of one master narration.
2. Speech rate changed from recovered **+8%** to **-4%/-8%**.
3. Kling lipsync on clips longer than speech → mouth motion in silence.
4. Scene cuts interrupting words; captions drifted from speech.
5. Pronunciation used `AH-mih-kor` without owner audition vs `AM ih core`.
6. Automated A/V metrics ≠ professional acceptability.

## 3–10. Engine improvements (permanent Creative Studio modules)

| Module | Path |
|---|---|
| Brand pronunciation dictionary | `brand_pronunciation.py` |
| Voice engine + audition | `voice_engine.py` |
| Master narration workflow | `master_narration.py` |
| Lip-sync strategy / quotes | `lipsync_strategy.py` |
| Unified AV timeline | `av_timeline.py` |
| Caption verification | `caption_verify.py` |
| Media QC gates | `media_qc_gates.py` |
| Owner API routes | `router.py` (`/voice/*`, `/brand-pronunciation`, `/narration/*`, `/timeline/*`, `/lipsync/strategy`) |

## 11. Regression tests

See `backend/tests/test_nova_creative_professional_av_engine.py` (+ prior `test_av_sync_pipeline.py`).

## 12–14. Auditions + costs

Free edge-tts brand + narration samples under `evidence/creative_studio/voice_auditions/`.

| Item | USD | Status |
|---|---|---|
| Brand pronunciation auditions | $0.00 | Generated |
| Full narration samples (both variants) | $0.00 | Generated |
| Short sync-proof narration (voice only) | $0.00 | Generated |
| **Option A** Kling lipsync on Genova still | **$0.014** | Quote only — needs approval |
| **Option B** ~8s standing I2V + lipsync | **~$0.574** | Quote only — needs approval |
| Full 30s commercial regen | — | **Blocked** until short proof passes |

Prior spend: $2.9462. Remaining of prior $8 ceiling ≈ $5.05 — **not** automatic authorization.

## 17. Readiness assessments

| Layer | Ready? |
|---|---|
| Software / engine | **Yes** — modules + APIs + regression tests |
| Media quality (owner-acceptable commercial) | **No** — awaiting pronunciation + short sync proof approval |

## 18. Remaining limitations

- edge-tts has no phoneme/viseme stream (estimates only).
- ElevenLabs / Azure Speech catalogued but disabled (no purchase).
- OpenAI voice gated until LIVE + spend approval.
- Kling unsuitable as sole continuous walk-and-talk.
- No paid Genova sync video in this delivery.

## 19. Owner approval request

Please approve:

1. Pronunciation variant: **AM ih core** or **AH-mih-kor** (listen to samples).
2. Voice profile: recovered **Jenny +8%** or another free catalog voice.
3. Short narration sample for the chosen variant.
4. Paid short sync proof: **Option A ($0.014)** or **Option B (~$0.574)**.
5. Only after (4) passes watch-and-listen: authorize full 30s remake.
