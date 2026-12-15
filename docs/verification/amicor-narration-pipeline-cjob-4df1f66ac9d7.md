# AMICOR Creative Studio — Permanent Narration Pipeline Correction

**Production job:** `cjob_4df1f66ac9d7`  
**Symptom:** Owner saved the AMICOR AI presenter script, then heard older Operations Agent / “AI operations workspace” + “Busywork piles up…” narration in the generated commercial.

## Root causes (spoken path)

1. **UI project hijack:** `ensureSecondCommercialSelected()` always forced Build 30s onto the “Second Commercial” project (or hardcoded `cproj_eadc72d001ca`) whenever it existed. Saving the AMICOR AI script on the owner’s active project therefore never reached TTS — the job rendered the older storyboard project instead.
2. **Storyboard TTS fallback:** Walking commercial / voice generation could still assemble from storyboard or cached audio when the selected presenter script was absent on the render project.
3. **Cached audio reuse:** `assemble_final_promo` reused the newest GENERATED audio URL without checking it matched the selected presenter script.
4. **Metadata-only gates:** Prior readiness checks could pass while the actual TTS `spoken_script` still carried legacy storyboard copy.

Ruled out: wav-file cache inside a single walking render (each run synthesizes into a fresh temp dir), and mux of a different track within that same render.

## Permanent correction

1. **UI:** `ensureActiveCommercialProject()` keeps the owner’s active project; Second Commercial is only selected via the explicit button. Build / license / checkout use the active project. Before walking render, the presenter textarea is saved onto that same project.
2. **Selection → TTS:** Walking commercial passes the resolved selected presenter script into `render_walking_commercial` with `preserve_full_script=True`.
3. **Spoken-audio gate:** After render, compare actual TTS `spoken_script` to the selected script (`spoken_matches_selected_script`). Reject `LEGACY_STORYBOARD_OVERRIDE` / `NARRATION_MISMATCH` and delete the mismatched media.
4. **Cache invalidation:** Saving a presenter script marks mismatched prior audio assets `invalidated_by_presenter_script`. Final promo skips stale audio and regenerates from the selected script.
5. **Voice generation:** Prefers selected presenter script over storyboard `script` / `voiceover` assets.

## Evidence

- Regression: `backend/tests/test_nova_creative_narration_pipeline.py` (+ prior presenter selection tests)
- Edge-TTS check: `test_edge_tts_spoken_script_matches_selected_amicor_ai_not_legacy` asserts the synthesized spoken string matches AMICOR AI and rejects the legacy Operations Agent pitch
- No paid providers, token rotation, or unauthorized publishing

## Owner rebuild

1. Select the project that holds the AMICOR AI script (do not rely on “Select Second Commercial” unless that is intentional).
2. Confirm the presenter script textarea, Save if needed.
3. Accept voice license on that project.
4. Build 30s — banner shows `Active: <that project id>`.
5. Confirm spoken narration and captions match AMICOR AI, not “operations workspace” / “Busywork”.
