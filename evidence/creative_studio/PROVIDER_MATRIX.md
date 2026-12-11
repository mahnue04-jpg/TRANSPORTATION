# Creative Studio Provider Matrix

Inventory date: 2026-12-11  
Branch tip at inventory: `e6d156ec` (`cursor/creative-studio-acceptance-266f`)  
Source of truth: `backend/app/core/nova/creative_studio/flags.py`, `providers.py`, `kling.py`  
LIVE flags during acceptance: **all OFF** (never submit paid Kling/fal/D-ID/Runway jobs)

## Status vocabulary

| Label | Meaning |
| --- | --- |
| **AVAILABLE** | Credential present **and** LIVE flag(s) ON — paid generation may run |
| **DISABLED** | Credential present, LIVE flag(s) OFF — configured but blocked |
| **CONFIG_REQUIRED / unavailable** | Credential missing — cannot run even if LIVE were ON |
| **PAID** | Cost-bearing remote provider (must stay gated) |
| **LOCAL / FREE** | Offline or free local engine (no credit purchase) |

## Paid remote providers (acceptance stance)

| Provider ID | Kind | Credential | LIVE gate(s) | Observed status | Classification |
| --- | --- | --- | --- | --- | --- |
| `openai_image` | image | `OPENAI_API_KEY` | `NOVA_CREATIVE_IMAGE_LIVE_ENABLED` | **CONFIG_REQUIRED** (key absent) | PAID / unavailable |
| `runway_video` | video (selected default: `NOVA_CREATIVE_VIDEO_PROVIDER=runway`) | `RUNWAYML_API_SECRET` or `NOVA_CREATIVE_VIDEO_API_KEY` | `NOVA_CREATIVE_VIDEO_LIVE_ENABLED` | **CONFIG_REQUIRED** (key absent) | PAID / unavailable |
| `fal_kling_video` | video (when selected `fal`/`kling`/`fal_kling`) | `FAL_KEY` | `NOVA_CREATIVE_VIDEO_LIVE_ENABLED` **and** `NOVA_CREATIVE_KLING_LIVE_ENABLED` | Credential **present**; LIVE OFF → would report **DISABLED** if selected | PAID / disabled |
| `fal_kling_avatar_v2` | talking_avatar | `FAL_KEY` | `NOVA_CREATIVE_VIDEO_LIVE_ENABLED` **and** `NOVA_CREATIVE_KLING_LIVE_ENABLED` | **DISABLED** (`live_flag_off`; `FAL_KEY` set) | PAID / disabled |
| `openai_voice` | voice | `OPENAI_API_KEY` | `NOVA_CREATIVE_VOICE_LIVE_ENABLED` | **CONFIG_REQUIRED** (key absent) | PAID / unavailable |
| `d-id` | talking_presenter | `DID_API_KEY` | `NOVA_CREATIVE_TALKING_PRESENTER_LIVE_ENABLED` | **CONFIG_REQUIRED** (key absent) | PAID / unavailable |

### Credential presence vs LIVE (this environment)

| Env | Present? | Notes |
| --- | --- | --- |
| `FAL_KEY` | **Yes** | Must **not** authorize spend; LIVE flags remain OFF |
| `OPENAI_API_KEY` | No | Image + OpenAI voice unavailable |
| `DID_API_KEY` | No | D-ID unavailable |
| `RUNWAYML_API_SECRET` / `NOVA_CREATIVE_VIDEO_API_KEY` | No | Runway unavailable |
| All `NOVA_CREATIVE_*_LIVE_ENABLED` | **OFF** | Hard rule for this acceptance run |

`flags.creative_guardrails()` also exposes `PAID_PROVIDER_LIVE_DEFAULT_OFF: true` and planning-mode defaults. Credentials alone never activate cost-bearing generation.

## Local / free engines used for Phases 2–4 media

| Engine | Module | Cost | Role in this acceptance |
| --- | --- | --- | --- |
| Walking commercial / Genova local path | `walking_presenter.render_walking_commercial_30s` | Free (`edge-tts` neural TTS; no OpenAI/fal/D-ID/Runway) | **C** AMICOR 30s commercial |
| Offline title-card montage | `offline_commercial.render_offline_montage` | Free (`espeak-ng`) | Available fallback; not primary for C |
| Synthetic motion fixture | `synthetic_motion_fixture.render_synthetic_motion_mp4` | Free (ffmpeg lavfi) | Probe only — **not** represented as provider media |
| Drama plan + assembly contracts | `drama.parse_plan` / `assemble_drama` shape | Paid voice/video when LIVE; **local fallback** for acceptance | **D** drama pilot |
| Local multi-scene assembler | `scripts/produce_creative_studio_acceptance_media.py` + Pillow/ffmpeg/`edge-tts` | Free | **A** short movie, **B** cartoon, **D** local drama motion |

## Honesty rules (enforced in evidence)

1. LIVE paid providers stay **OFF**; no Kling/fal/D-ID/Runway job submission.
2. Synthetic / illustrated / local assembly outputs are labeled `LOCAL_SYNTHETIC` / `local_*` — never as real provider media.
3. Genova commercial without an approved photoreal still uses the **illustrated Genova local path** and records that honestly.
4. If photoreal quality beyond local walking were required, stop and write `OWNER_COST_APPROVAL_REQUEST.md` — do not spend.

## Summary for acceptance

| Bucket | Providers |
| --- | --- |
| Available (LIVE ON + credential) | **None** |
| Disabled (credential + LIVE OFF) | `fal_kling_avatar_v2` (and Kling video if selected) |
| Unavailable / CONFIG_REQUIRED | `openai_image`, `runway_video`, `openai_voice`, `d-id` |
| Paid (gated) | All remote image/video/voice/avatar/presenter adapters above |
| Local free path for productions | Walking presenter, edge-tts, espeak-ng, Pillow+ffmpeg assembly |
