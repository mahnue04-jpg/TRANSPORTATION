# Grok Voice Engine Integration (into existing AMICOR architecture)

## Scope
Integrated Cursor marketplace **Grok Voice** plugin capabilities into shared Nova voice modules and Creative Studio. No standalone product. No paid Grok API calls submitted (`XAI_API_KEY` unset; spend flags off).

## Official pricing (docs.x.ai)
| Mode | Rate |
|---|---|
| TTS | **$15 / 1M characters** |
| STT REST | **$0.10 / hr** |
| STT streaming | **$0.20 / hr** |
| Speech-to-speech | **$0.08 / min** + $0.004 / text input |

The Cursor plugin is **not** free API usage.

## What shipped
- `backend/app/core/nova/voice/` — provider-independent module (TTS/STT/STS, VAD, PTT, interruption, session recovery, multilingual declarations)
- Grok adapters: TTS prepare/synthesize (gated), STT prepare/transcribe (gated), realtime ephemeral secrets (gated)
- Creative Studio catalog entries for Grok Eve/Ara/Rex/Leo — **live_gated**
- Owner-approved **Jenny Neural +8%** remains default; Grok cannot replace it without comparative approval
- Brand `replace` map for AMICOR / getamicor.com
- APIs: `GET /voice/grok/status`, `POST /voice/grok/tts/prepare`, `POST /voice/grok/realtime/ephemeral-secret`
- Zero-cost Jenny comparison sample + prepared (blocked) Grok audition payloads

## Security
- `XAI_API_KEY` server-only
- STS uses ephemeral client secrets when authorized
- Mic consent / recording consent required for realtime
- Diagnostic logging policy: development-only + redaction
- LIVE Stripe remains disabled

## Comparison evidence
See `evidence/creative_studio/grok_voice_integration/JENNY_VS_GROK_COMPARISON.json` and `compare_jenny_plus8.wav`. Grok audio samples require separate owner spend approval.

## Genova sync tests (separate $0.60 auth)
- Test A submitted: **$0.014** Kling lipsync — **FAIL** on human AV inspection (weak mouth articulation; website ASR unclear). Test B **not started**.
