# AMICOR Creative Studio — Presenter Script Selection Fix

**Production job referenced:** `cjob_d4685546b74d`  
**Defect:** 30s walking commercial narrated the older AMICOR NOVA storyboard script after the owner saved a new AMICOR AI presenter script.  
**Constraint honored:** no paid generation, no token rotation, no unauthorized publishing, Growth Agent / Enterprise / auth / Stripe controls untouched.

## Root cause

`CreativeStudioService.render_walking_commercial` always assembled narration from storyboard scenes via `script_from_scenes(...)` and never consulted saved `presenter_script` assets. Saving a presenter script therefore had no effect on walking-commercial assembly.

## Correction

1. `save_selected_presenter_script` marks the latest saved script as selected/approved and stores `approved_presenter_script_asset_id` on the project.
2. Walking commercial assembly resolves that selected script first; storyboard copy remains planning-only and cannot silently override it.
3. Narration, captions, lip-envelope timing, audio/video asset `content`, and metadata (`script_source`, `script_matches_selected`, `speech_complete`) stay synchronized to the selected script.
4. Approved presenter scripts are not hard-truncated or silently word-trimmed to fit; oversized scripts fail with `SCRIPT_TOO_LONG` instead of shipping truncated speech. Storyboard-only duration fitting may still shorten copy (legacy), but that path cannot override a selected presenter script.
5. Production readiness now tracks `narration_script` alignment and refuses `production_ready` when storyboard narration overrides a selected presenter script or speech is incomplete. Illustrated fallback / failed pipeline assets are `PREVIEW_ONLY` or `NEEDS_REPAIR`, not falsely commercial-ready.

## Regression coverage

`backend/tests/test_nova_creative_presenter_script_selection.py`

- explicit presenter script wins over conflicting storyboard scenes
- save/resolve keeps the latest approved presenter script
- mocked 30s walking commercial receives the selected presenter script (`preserve_full_script=True`)
- export blocks readiness when storyboard narration overrides the selected script
- export allows readiness when presenter script, audio, captions metadata, and video stay aligned

Also re-validated: `tests/test_nova_creative_export_pipeline_gate.py`.

## 30s workflow evidence (offline / non-billable)

1. Create project → generate storyboard (legacy AMICOR NOVA voiceover).
2. Save AMICOR AI presenter script via `save_selected_presenter_script`.
3. Assemble walking commercial: renderer receives `script=<presenter>` and `preserve_full_script=True` even while storyboard scenes still contain the older copy.
4. Job id continues to use `cjob_*` prefix; assets record `script_source=presenter_script`.
5. Export package `script` prefers the selected presenter script; readiness `narration_script` is GREEN only when aligned.

Local pytest (no spend): `test_nova_creative_presenter_script_selection.py` + `test_thirty_second_walking_commercial_and_green_license` — all green after restricting hard trim failure to selected presenter scripts (storyboard-only CI path remains valid).

No fal / Kling / D-ID / OpenAI / Stripe live charges were invoked for this correction.
