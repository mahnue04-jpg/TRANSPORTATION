# Issue #693 — capability inventory & implementation sequence

**Status:** Inventory only. **Do not start expansion code** until core Creative Studio production acceptance and commercial stabilization gates pass.

**Gates (prerequisites):**
1. Core Creative Studio live acceptance (trailing slash, media durability, free assemble/export)
2. Existing commercial product stabilization
3. Rebranding trademark clearance (#691/#692) before customer-facing rename publish

## Already present (reuse / extend)

| Capability | Existing location / notes |
|---|---|
| Project store + owner scoping | `creative_studio/store.py`, router auth |
| Free local walking commercial 15/30/60 | `walking_presenter.py`, `/assemble/walking-commercial` |
| Offline title-card montage (preview) | `offline_commercial.py` |
| Narration (edge-tts / espeak paths) | walking presenter + offline montage |
| Phoneme / local lip-sync helpers | walking presenter pipeline |
| Cloud lip-sync adapters (gated/paid) | fal Kling / D-ID paths — **owner-gated, stay OFF by default** |
| Captions / export / playback readiness | `export.py`, studio UI download |
| Director-style growth plan import | `director` + Central assignment modules |
| Ops / Enterprise report snapshot | `creative_ops_report.py` (tenant-isolated) |
| Stripe TEST checkout + LIVE fail-closed | `studio_checkout.py`, revenue gap tests |
| Film / media durable disk prefix | `/media/nova-creative` |

## Missing for Issue #693 scope

| Capability | Gap |
|---|---|
| Professional cinematic production (camera language, shot grammar beyond commercial) | Not a first-class product mode |
| Realistic consistent characters across scenes | No continuity registry / character bible |
| Original movie soundtrack composition | No scoring / composition pipeline |
| Vocal recording studio (authorized import + consent) | No multitrack vocal booth / consent ledger |
| Beats, arrangements, tempo/key alignment | Missing |
| Multitrack mixing / mastering / stems | Missing |
| Music video beat-aligned edit | Missing |
| Director AI / Sound Engineer AI / QC AI as product roles | Partial director import only; no SE/QC agents |
| Professional studio intro + closing credits templates | Missing as reusable assets |
| High-quality export presets for film/music (beyond current commercial bands) | Partial (15/30/60 commercial) |
| Rights: artist consent, composition/master licenses | Not modeled for music catalog |

## Recommended implementation sequence (after gates)

1. **Audit & freeze shared AV/project APIs** used by commercials (no new infra).
2. **Rights & consent model** (composition/master/voice/likeness) before any music ingest.
3. **Soundtrack MVP:** original score generation + WAV/MP3 export on existing media disk (free/local only).
4. **Vocal import** with explicit consent flags (no cloning).
5. **Beat/arrangement + tempo sync** hooked to scene timeline.
6. **Multitrack mix/master + stems** on existing FFmpeg stack.
7. **Music video mode:** beat-aligned cut using existing project/storyboard.
8. **Director / SE / QC AI** as review roles over existing jobs (no paid providers without approval).
9. **Intro/credits templates** + higher export presets.
10. **Verify** one original song + short synchronized video; prioritize *The Return: Liberia 1847* (Feb 2027 trailer fallback).

## Explicit non-goals until approved

- New paid providers, subscriptions, or infrastructure
- Token rotation
- Automatic public publishing
- Unauthorized voice cloning
