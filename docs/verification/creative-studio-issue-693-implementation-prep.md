# Issue #693 — professional production implementation prep (gated)

**Status:** Prepared handoff only. **Do not start expansion code** until prerequisite gates pass.  
**Issue:** https://github.com/mahnue04-jpg/TRANSPORTATION/issues/693  
**Owner roadmap:** https://docs.google.com/document/d/10jI5Hzf-NcgrVlhDlLLy2lpuQHrEz0HR3oKifJ3OLR8/edit  
**Related inventory:** `docs/verification/creative-studio-issue-693-capability-inventory.md`  
**Core acceptance ref:** `docs/verification/creative-studio-final-live-accept-2026-12-14-REPORT.md`

## Prerequisite gates (must all be true)

1. Creative Studio live host on accepted tip (`67a95b0d` or later approved tip on `fix/creative-studio-restore-page-20261031`).
2. Trailing-slash Creative shell + durable Genova media — **passed** in final live accept.
3. Free commercial path (narration / phoneme lip-sync / captions / export / playback) — **pipeline passed**; host-side assemble still **HOLD** until owner voice-license acceptance on `cproj_b2f02eb88e8c`, then preview/download + visual lip-sync verify.
4. Existing commercial product stabilization (Growth/Enterprise `operations_linked` + `bidirectional`) — **passed**. Signed-in project list (14 records) cleared via owner UI evidence.
5. Rebrand trademark clearance (#691/#692) before any customer-facing rename publish — **still held**.
6. No new paid providers, infrastructure, token rotation, credential sharing, or spend without approval.
7. Historical film asset reconciliation — **separate** from commercial inventory; do not block optional #693 prep docs, but feature slate work waits on film inventory.

## Owner-approved scope (from Issue #693 + roadmap)

### Music / soundtrack / music video

- Original scoring; authorized vocal import/recording (consent required)
- Beats/arrangements; tempo/key alignment; multitrack mix/master; stems
- Scene cue sync; WAV/MP3/stems export
- Beat-aligned music video editing; character continuity
- Rights ledger: artist consent, voice/likeness, composition/master licenses
- No unauthorized cloning or automatic publishing

### Professional cinematic upgrades (after core gate)

- Reusable authorized character library; facial/body performance; continuity
- Virtual camera/lighting; cinematic VFX; multicamera timeline; color grading
- Director / composer / continuity / sound / QC / production assistants (roles on existing jobs)
- Subtitles + authorized dubbing
- Target disclosure: genuine 4K UHD where supported; 24 fps (+ alts); validated HDR only; 24-bit 48 kHz WAV masters; label upscales honestly

### Priority film

- *The Return: Liberia 1847* for February 2027 (trailer fallback); preserve approved film order
- Do not delay historical film for optional premium upgrades

## Reuse first (exact modules)

| Area | Files / surfaces |
|---|---|
| Projects / owner scoping | `backend/app/core/nova/creative_studio/store.py`, `db_models.py`, `router.py` |
| Free commercial A/V | `walking_presenter.py`, `presenter_media.py`, `pipeline_verify.py`, `export.py` |
| Offline montage | `offline_commercial.py` |
| Media durability | `media_durability.py`, `/media/nova-creative` |
| Ops / Enterprise strip | `creative_ops_report.py`, Health ISF dashboard creative strip |
| Growth plan import | `growth_director_import.py`, `central_assignment_import.py` |
| Checkout fail-closed | `studio_checkout.py` |
| Flags / paid gates | `flags.py`, Kling/fal adapters stay **OFF** by default |

## Gap → implementation sequence (after gates)

1. **Freeze audit** of shared AV/project APIs (document contracts; no new infra).
2. **Rights & consent model** (composition/master/voice/likeness) before music ingest — new small module under `creative_studio/` + migration only when approved.
3. **Soundtrack MVP** on existing FFmpeg + media disk: score → WAV/MP3 export (free/local only).
4. **Vocal import** with explicit consent flags (no cloning).
5. **Beat/arrangement + tempo sync** hooked to scene timeline.
6. **Multitrack mix/master + stems**.
7. **Music video mode** (beat-aligned cut) reusing storyboard/assemble patterns.
8. **Director / SE / QC assistants** as review roles over existing jobs (not separate products).
9. **Intro/credits templates** + higher export presets (disclose upscaling).
10. **Verify** one original song + short synchronized video; prioritize *The Return* trailer path.

## Proposed tests (author when implementation starts)

| Suite | Intent |
|---|---|
| Extend `test_nova_creative_pipeline_verify.py` | A/V sync, clipping, frame drops for music-video proofs |
| New `test_nova_creative_music_rights.py` | Consent flags fail-closed; no clone path |
| New `test_nova_creative_soundtrack_export.py` | WAV/MP3/stems on media root without paid providers |
| Keep Growth S2S + Stripe protection suites green | No regression to commercial ops |

## Explicit non-goals until approved

- New paid providers / subscriptions / infrastructure
- Token rotation
- Automatic public publishing
- Unauthorized voice cloning
- Merging draft PR #413 or retargeting Render to `main`
- Customer-facing rebrand publish before trademark clearance

## Current blockers before coding #693

1. Owner voice-license acceptance on `cproj_b2f02eb88e8c`, then free host 30s assemble + preview/download + visual lip-sync (readiness still **NEEDS WORK**).
2. Historical film asset reconciliation (separate from the 14 commercial projects).
3. Trademark clearance for public rename surfaces.
4. Explicit owner “start #693 implementation” after gates above.

## Spend

**$0** for this prep document. No expansion deployment authorized.
