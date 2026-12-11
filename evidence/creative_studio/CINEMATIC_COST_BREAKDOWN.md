# Advanced cinematic production — prep & itemized costs

**Status:** Prepared only. **No paid generation submitted.** LIVE flags remain OFF.

## Photoreal Genova presenter (prep)

| Step | Zero-cost status | Paid path (not executed) |
| --- | --- | --- |
| Studio plate 720×1280 | Done (`genova/`) | Replace with licensed photoreal capture |
| Walk motion | Local walk-illusion | Kling / fal motion pack |
| Facial / lip sync | Phoneme/RMS overlay | fal Kling lipsync or D-ID talking head |
| Consistency across scenes | Single plate reuse | Same approved identity asset + seed/profile lock |

### Readiness blockers before paid Genova

1. Owner-approved likeness rights / license GREEN  
2. Explicit spend authorization (below)  
3. `NOVA_CREATIVE_*_LIVE_ENABLED` still stay OFF until separate owner activation  

## Itemized provider cost estimates (planning only)

Internal $49 commercial ceiling: **$8.00** COGS. Quotes must be re-probed at submit time.

| Work item | Provider path | Est. USD | Notes |
| --- | --- | --- | --- |
| Genova still (1× identity) | fal image / owner photo ingest | $0.00–$0.50 | Prefer owner-supplied still |
| Genova walk / motion (6× ~5s) | fal Kling video | $3.00–$6.00 | Must stay ≤ $8 with lipsync |
| Lip sync pass | fal Kling lipsync / avatar | $1.00–$2.50 | Optional if motion includes mouth |
| Voice | edge-tts (current) or OpenAI voice | $0.00 / $0.20–$1.00 | Keep edge-tts unless approved |
| **C commercial subtotal** | | **≤ $8.00** | Customer price $49 |
| A short movie (6–10 shots) | fal/Kling + voice | $15–$40 | Not for sale |
| B cartoon pack | image+video | $10–$30 | Not for sale |
| D drama pilot + ep2 | multi-voice + video | $20–$50 | Not for sale |
| **Acceptance band total** | | **≤ $128** | Consolidated ask |

## Verified pricing probe (2026-12-11, GET only — no generation)

| Endpoint | Unit price | 5s estimate |
| --- | --- | --- |
| `fal-ai/kling-video/v2.5-turbo/pro/image-to-video` | $0.07 / second | **$0.35** |
| `fal-ai/kling-video/lipsync/audio-to-video` | $0.014 / unit | verify units at submit |
| `fal-ai/kling-video/ai-avatar/v2/standard` | $0.0562 / second | $0.281 / 5s (talking avatar; not walk proof) |

**First proof max expenditure: $1.00.**

## Lowest-cost viable approaches

1. **Animatic only ($0):** local storyboard preview — **not** a commercial deliverable.  
2. **5s Genova photoreal proof:** authorize ≤ **$1.00** (expected **$0.35** I2V).  
3. **Photoreal 30s commercial only (after 5s QC):** authorize ≤ **$8**; keep A/B/D non-commercial.  
4. **Full cinematic acceptance:** authorize ≤ $128 band; still no LIVE Stripe; still no store listing for A/B/D until QC accepted.

## Advanced workflow prep (configured, gated)

| Workflow | Config observed | LIVE |
| --- | --- | --- |
| fal / Kling | `FAL_KEY` present | OFF |
| OpenAI image/voice | key absent | unavailable |
| D-ID | key absent | unavailable |
| Runway | key absent | unavailable |
| Character profiles (drama) | `drama_character_profiles.json` | local reuse verified |

Do not set `authorize_provider_submit` / LIVE flags without explicit owner authorization after reviewing this breakdown.
