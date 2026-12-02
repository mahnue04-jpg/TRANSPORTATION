# Nova Receptionist — OpenAI Realtime + live-test controls (#527)

**Status:** Implemented offline / refuse-closed. Kill switch remains **on**. `REAL_VOICE` remains hard-coded **False**. No live calling, no API credit purchase, no hosting upgrade.

## OpenAI Realtime evaluation (Twilio Media Streams)

| Question | Result |
|---|---|
| Single provider for STT + conversation + TTS? | **Yes** — OpenAI Realtime speech-to-speech |
| Compatible with Twilio Media Streams? | **Yes** — both use **G.711 μ-law (`audio/pcmu`) @ 8 kHz**; bridge without transcoding |
| Bridge | Twilio `media.payload` ↔ Realtime `input_audio_buffer.append` / `response.output_audio.delta` |
| Code | `backend/app/core/nova/growth_agent/voice/openai_realtime.py` |

Live Realtime sockets still refuse until a separate change-controlled `REAL_VOICE` release **and** live arm flags. This revision records session config and supports injected sockets for tests only (no implicit egress).

## Exact API credential required

| Credential | Purpose |
|---|---|
| **`OPENAI_API_KEY`** | Sole paid AI credential for OpenAI Realtime (STT + conversational intelligence + natural voice) |

Optional (non-secret defaults):

| Key | Example | Purpose |
|---|---|---|
| `NOVA_GA_OPENAI_REALTIME_MODEL` | `gpt-realtime` | Realtime model id |
| `NOVA_GA_CONVERSATIONAL_AI_PROVIDER` | `openai_realtime` | Select Realtime as the voice AI provider (after live arm) |

Do **not** set `TWILIO_ACCOUNT_SID` / `TWILIO_FROM_NUMBER` on h799 (keeps SMS triad off). Keep `TWILIO_AUTH_TOKEN` for webhook signatures only.

## Enforceable live-test controls

Module: `voice/live_controls.py`

| Control | Default | Env / mapping override |
|---|---|---|
| Spend ceiling | **$5.00 / 24h** | `NOVA_GA_VOICE_TEST_SPEND_CEILING_USD` / `meta.test_spend_ceiling_usd` |
| Per-attempt reserve | **$2.00** | `NOVA_GA_VOICE_TEST_RESERVE_PER_ATTEMPT_USD` |
| Max attempts / 24h | **2** | `NOVA_GA_VOICE_TEST_MAX_ATTEMPTS_24H` |
| Max call duration | **300 s (5 min)** | `NOVA_GA_VOICE_TEST_MAX_CALL_SECONDS` / `meta.max_call_seconds` |
| Max concurrent calls | **1** | `NOVA_GA_VOICE_MAX_CONCURRENT_CALLS` |
| Caller allowlist | fail-closed when controls on | `NOVA_GA_VOICE_ALLOWED_CALLERS` (comma E.164) and/or `meta.allowed_callers` |

Enable controls with `NOVA_GA_VOICE_TEST_CONTROLS_ENABLED=true` and/or `meta.live_test_controls=true`.  
Kill switch always wins (staging mapping for `+17633437114` stays kill-switched until separate owner clear).

## Secure Render configuration (h799) — do not paste secrets in chat

Dashboard → `nova-receptionist-staging-h799` → Environment:

1. **Add secret** `OPENAI_API_KEY` = (from OpenAI platform; never commit / never paste into tickets)
2. Keep existing `TWILIO_AUTH_TOKEN` (already present)
3. Add (non-secret) when preparing the authorized window — **still leave kill switch on / do not arm live yet**:
   - `NOVA_GA_VOICE_TEST_CONTROLS_ENABLED=true`
   - `NOVA_GA_VOICE_TEST_SPEND_CEILING_USD=5`
   - `NOVA_GA_VOICE_TEST_MAX_ATTEMPTS_24H=2`
   - `NOVA_GA_VOICE_TEST_MAX_CALL_SECONDS=300`
   - `NOVA_GA_VOICE_MAX_CONCURRENT_CALLS=1`
   - `NOVA_GA_VOICE_TEST_RESERVE_PER_ATTEMPT_USD=2`
   - `NOVA_GA_VOICE_ALLOWED_CALLERS=+1XXXXXXXXXX` *(owner authorized From number)*
   - `NOVA_GA_CONVERSATIONAL_AI_PROVIDER=openai_realtime` *(selection only; egress still gated)*
4. **Do not set yet:** `NOVA_GA_LIVE_VOICE_ARM`, `NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED`, `NOVA_GA_CONVERSATIONAL_AI_HTTP_ENABLED`
5. Redeploy the **same** approved tip SHA after env changes (autoDeploy stays **off**)
6. Confirm plan remains **free** / no hosting upgrade

## Still blocked for live activation

1. `OPENAI_API_KEY` not yet on Render  
2. Owner caller E.164 not yet configured in allowlist  
3. `REAL_VOICE` hard-off on tip until change-controlled release  
4. Kill switch on `+17633437114`  
5. Separate owner authorization to clear kill switch and place the first call  

## Pricing note (estimates only — no purchase in this step)

| Component (≤5 min) | Typical | Worst-case |
|---|---|---|
| Twilio inbound + Media Streams | ~$0.15 | ~$0.15 |
| OpenAI Realtime (`gpt-realtime`) | ~$0.30 (cached) | ~$1.69 (uncached) |
| **Combined** | ~$0.45 | **~$1.84** |

Conservative reservation: **$2.00 / attempt** (covers Twilio + OpenAI Realtime worst-case with contingency). Two attempts ⇒ **$4.00** reserved against the **$5.00** ceiling; a third attempt or over-ceiling reserve is refused in-app. Persistent meters: `voice_live_test_attempt` + `voice_live_test_spend` on `GaUsageEvent`.
