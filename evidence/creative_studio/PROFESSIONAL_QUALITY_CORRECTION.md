# Professional quality correction package

Date: 2026-12-11  
Branch: `cursor/creative-studio-acceptance-266f`  
LIVE payments: **OFF**  
Paid provider submit: **none**

## Verdict

Improved **local procedural** productions shipped with honest classifications.  
They are **not** photoreal cinematic delivery. Owner spend approval is still required for Kling/fal/D-ID/Runway cinematic media.

## Phase 1 — engine honesty

| Change | Result |
| --- | --- |
| `genova_photoreal_plate` | Deprecated; always `false`. Plate path → `local_studio_plate_walk_illusion` |
| Procedural path | `local_procedural_character_animation` |
| `production_quality_class` | `local_procedural` \| `local_plate_illusion` \| `provider_cinematic_gated` |
| `real_motion` / `realistic_human_performance` | Forced `false` for local engines |
| `professional_pipeline.py` | Stage audit + gated capability matrix (no network spend) |
| `character_identity.py` | Reusable owner-scoped character profiles |
| `scene_revision.py` | Selective scene edit / reorder / regenerate plan |

## Phase 2 — five productions (re-rendered)

| ID | File | Class | Notes |
| --- | --- | --- | --- |
| C | `C_amicor_commercial_30s.mp4` + horizontal 16:9 | `local_procedural` | African-American navy presenter, articulated walk, no Genova plate |
| A | `A_short_movie.mp4` / Harbor Charts | `local_procedural` | Two characters, multi-scene dialogue |
| B | `B_cartoon.mp4` / Pixel Park | `local_procedural` | Walk/jump limbs, distinct voices |
| D | `D_drama_pilot.mp4` | `local_procedural` | Camera cutaways (two-shot / close-up / reaction) |
| D2 | `D_drama_episode2_profile_reuse.mp4` | `local_procedural` | Same profiles/voices as pilot |

## Phase 3 — customer workflow

- Character CRUD + attach-to-project API
- Scene revise / reorder / selective-regenerate endpoints
- Platform export profiles include cinematic horizontal + mobile vertical
- UI labels no longer imply photoreal from plate/procedural previews

## What still needs owner approval

See `OWNER_COST_APPROVAL_REQUEST.md` — single consolidated ask.  
No credits purchased. No LIVE Stripe activation.
