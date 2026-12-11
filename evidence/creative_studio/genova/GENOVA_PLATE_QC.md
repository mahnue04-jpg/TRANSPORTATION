# Genova Presenter Plate QC

QC date: 2026-12-11  
Plate path: `evidence/creative_studio/genova/genova_presenter_plate_720x1280.png`  
Intended consumer: `walking_presenter._prepare_presenter_plate` → `render_walking_commercial_30s`

## Honesty label (required)

**Prepared studio plate for the local walk-illusion path.**  
This asset is a local Pillow-composed vertical still made for zero-paid-spend acceptance QC. It is **not**:

- a paid photoreal Genova capture
- a Kling / fal / D-ID / Runway likeness still
- an owner-approved licensed photoreal asset

Code may report `visual_mode=genova_photoreal_plate` when any presenter plate is attached; that engine flag means “plate path engaged,” not that this file is a photoreal capture. Treat this file as **studio prep / illustrated plate**.

## Quality checklist

| Check | Expected | Result |
| --- | --- | --- |
| Resolution | 720×1280 | **PASS** |
| Aspect | 9:16 portrait | **PASS** |
| Format | PNG RGB | **PASS** |
| Face framing | Face region in upper third; mouth near ~0.38 for portrait plate overlay | **PASS** (face center ≈0.30; mouth ≈0.38) |
| `_prepare_presenter_plate` load | Returns plate + `mouth_y_ratio` (portrait → 0.38) | **PASS** |
| License status | `unknown` / prep only — not GREEN commercial likeness | **unknown / prep** |
| Paid provider spend | None | **PASS** |

## Readiness blockers (honest)

1. **Likeness / license:** `license_status=unknown`. Not cleared for customer-facing “photoreal Genova” claims until an owner-approved capture with documented rights exists.
2. **Photoreal gap:** Plate is illustrated/studio-prepared. Cinematic photoreal office Genova remains gated behind owner cost approval (see `OWNER_COST_APPROVAL_REQUEST.md`).
3. **No paid avatar synthesis:** Walk motion is local plate + bob/stride illusion + phoneme mouth overlay — not Kling/D-ID re-synthesis.

## Ready for

- Local `render_walking_commercial_30s(..., presenter_image=<this plate>)` acceptance re-render
- Evidence under `evidence/creative_studio/productions/C_amicor_commercial_30s.mp4`

## Not ready for

- Marketing copy that claims live photoreal Genova talent capture
- Paid provider commercial submit without separate owner authorization
