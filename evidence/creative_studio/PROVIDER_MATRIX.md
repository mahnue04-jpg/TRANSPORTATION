# Creative Studio Provider Matrix

Inventory date: 2026-12-11  
Branch: `cursor/creative-studio-acceptance-266f`  
Prior media commit: `9e283279`  
Sources: `flags.py`, `providers.py`, `kling.py`  
Runtime snapshot: `evidence/creative_studio/provider_status_snapshot.json`  
LIVE flags during acceptance: **all OFF** — no paid Kling/fal/D-ID/Runway jobs submitted

## Status vocabulary (required buckets)

| Bucket | Definition |
| --- | --- |
| **available** | Credential present **and** LIVE flag(s) ON — paid generation may run |
| **disabled** | Credential present, LIVE flag(s) OFF — configured but blocked |
| **unavailable** | Credential missing (`CONFIG_REQUIRED`) — cannot run even if LIVE were ON |
| **paid** | Cost-bearing remote provider (must stay gated; never treat local/synthetic as this) |

Local/free engines are listed separately; they are **not** paid-provider media.

## Paid remote providers — observed inventory

Selected video provider env: `NOVA_CREATIVE_VIDEO_PROVIDER` → **`runway`** (default).

| Provider ID | Kind | Credential env | LIVE gate(s) | Observed API status | Bucket |
| --- | --- | --- | --- | --- | --- |
| `openai_image` | image | `OPENAI_API_KEY` | `NOVA_CREATIVE_IMAGE_LIVE_ENABLED` | `CONFIG_REQUIRED` | **unavailable** + **paid** |
| `runway_video` | video (selected) | `RUNWAYML_API_SECRET` / `NOVA_CREATIVE_VIDEO_API_KEY` | `NOVA_CREATIVE_VIDEO_LIVE_ENABLED` | `CONFIG_REQUIRED` | **unavailable** + **paid** |
| `fal_kling_video` | video (if selected `fal`/`kling`/`fal_kling`) | `FAL_KEY` | `NOVA_CREATIVE_VIDEO_LIVE_ENABLED` **and** `NOVA_CREATIVE_KLING_LIVE_ENABLED` | Independent probe: `DISABLED` (`FAL_KEY` set; LIVE off) | **disabled** + **paid** |
| `fal_kling_lipsync` | lipsync (Kling subclass) | `FAL_KEY` | same Kling LIVE pair | Not separately listed in `provider_statuses()`; inherits Kling credential/LIVE gates | **disabled** + **paid** (gated) |
| `fal_kling_avatar_v2` | talking_avatar | `FAL_KEY` | `NOVA_CREATIVE_VIDEO_LIVE_ENABLED` **and** `NOVA_CREATIVE_KLING_LIVE_ENABLED` | `DISABLED` (`live_flag_off`) | **disabled** + **paid** |
| `openai_voice` | voice | `OPENAI_API_KEY` | `NOVA_CREATIVE_VOICE_LIVE_ENABLED` | `CONFIG_REQUIRED` | **unavailable** + **paid** |
| `d-id` | talking_presenter | `DID_API_KEY` | `NOVA_CREATIVE_TALKING_PRESENTER_LIVE_ENABLED` | `CONFIG_REQUIRED` | **unavailable** + **paid** |

### Credential presence vs LIVE (this environment)

| Env / flag | Present / value | Implication |
| --- | --- | --- |
| `FAL_KEY` | **Yes** | Does **not** authorize spend; LIVE stays OFF |
| `OPENAI_API_KEY` | No | Image + OpenAI voice **unavailable** |
| `DID_API_KEY` | No | D-ID **unavailable** |
| `RUNWAYML_API_SECRET` / `NOVA_CREATIVE_VIDEO_API_KEY` | No | Runway **unavailable** |
| `NOVA_CREATIVE_IMAGE_LIVE_ENABLED` | OFF | Image paid path blocked |
| `NOVA_CREATIVE_VIDEO_LIVE_ENABLED` | OFF | Video + Kling paths blocked |
| `NOVA_CREATIVE_KLING_LIVE_ENABLED` | OFF | Kling/fal avatar/video blocked even if video LIVE were on alone |
| `NOVA_CREATIVE_VOICE_LIVE_ENABLED` | OFF | OpenAI voice blocked |
| `NOVA_CREATIVE_TALKING_PRESENTER_LIVE_ENABLED` | OFF | D-ID blocked |

`flags.creative_guardrails()` keeps `PAID_PROVIDER_LIVE_DEFAULT_OFF: true`. Credentials alone never activate cost-bearing generation.

## Bucket roll-up (acceptance)

| Bucket | Providers / engines |
| --- | --- |
| **available** (paid LIVE) | **None** |
| **disabled** (cred + LIVE off) | `fal_kling_avatar_v2`, `fal_kling_video` (probed), `fal_kling_lipsync` (gated) |
| **unavailable** | `openai_image`, `runway_video`, `openai_voice`, `d-id` |
| **paid** (all gated) | Every remote adapter above |
| **local / free (used)** | Walking presenter + edge-tts, espeak-ng offline montage, Pillow/ffmpeg assembly, `local_drama_render` |

## Local / free engines (Phases 2–4 media)

| Engine | Module | Cost | Role |
| --- | --- | --- | --- |
| Walking commercial / local procedural path | `walking_presenter.render_walking_commercial_30s` | Free (`edge-tts`) | **C** AMICOR 30s — `local_procedural_character_animation` (owner direction) or `local_studio_plate_walk_illusion` if a still is forced; never labeled photoreal |
| Offline title-card montage | `offline_commercial.render_offline_montage` | Free (`espeak-ng`) | Fallback only |
| Synthetic motion fixture | `synthetic_motion_fixture` | Free (ffmpeg lavfi) | Probe only — never labeled as provider media |
| Drama plan + local render | `drama.parse_plan` + `local_drama_render` | Free (edge-tts / espeak) | **D** pilot + profile reuse |
| Multi-scene assembler | `produce_creative_studio_acceptance_media.py` | Free | **A** short movie, **B** cartoon |

## Honesty rules

1. LIVE paid providers stay **OFF**; no Kling/fal/D-ID/Runway submission.
2. Synthetic / illustrated / local outputs are labeled `LOCAL_SYNTHETIC` / `local_*` — never as real provider media.
3. Genova commercial without an approved photoreal still uses the illustrated local path and records that honestly.
4. Photoreal quality **beyond** local walking requires owner spend approval — see `OWNER_COST_APPROVAL_REQUEST.md` (hold spend; **no credits purchased**).

## Acceptance verdict

Local free paths produced the four playable MP4s. Paid bucket remains gated. **No spend.**
