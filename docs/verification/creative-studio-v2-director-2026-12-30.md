# AMICOR Creative Studio V2.0 — Intelligent Production System

**Review candidate only. Release STOP remains ACTIVE. Do not merge or deploy.**

For independent review by Saye and Sherita. No production authorization is requested or implied.

## 1. Baseline

| Item | Value |
|---|---|
| Review base | PR #751 `cursor/creative-studio-v3-unified-dbe7` |
| Verified head | `20b66f258d0347c9d91958f18cc0243ed733e6c1` |
| This branch | `cursor/creative-studio-v2-director-a35a` |
| This PR base | `amicor/creative-audio-offline-refinement` (same as PR #751) |
| PR #751 CI (rechecked at start) | Cursor Bugbot, preview-regressions, qualification-regression, casting-db-integration, narration-image, backend-diagnostic — all **success** on `20b66f25` |
| Existing control IDs | 257 unique `id=` values in `index.html` at the PR #751 head; seven workspaces unchanged |
| After this candidate | 274 unique `id=` values (17 additive `director-v2-*`; 3 pre-existing `director-import-*` unchanged). No duplicate IDs. |
| Flag | `NOVA_CREATIVE_DIRECTOR_V2_ENABLED` default **OFF** |
| Isolated storage | `NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT` (never Creative media roots) |
| Protected project | Magical Forest Adventure + Mahyen/Issa/Yeawon cluster — fail closed. Guard never reads private media. |
| Spend | **$0 incremental.** No paid providers, no checkout, no new services, no parallel paid agents |

### Reused (not rebuilt)

Dashboard, Movie Studio, Commercial Studio, Music Studio, Image Studio, Media Library, Production Manager, existing `generate_content_pack` / script / storyboard, original soundtrack writer (`write_original_score`, MAX 120s concatenated for longer), soundtrack mix, walking/offline commercials, Movie Studio import/encode, Growth→Director import, Enterprise ops-report / enterprise-status, auth/owner gate, Release STOP, checkout (untouched).

### New only

Feature-flagged AMICOR AI Creative Director (Guided / Automatic / Professional), beginner onboarding example, isolated session store, action registry, protected-project guard, studio adapters that call existing services, generic long-form segment adapter, eight original fictional acceptance fixtures, additive Enterprise Director report, tests/CI.

## 2. Architecture

- **UI:** collapsible `AI Creative Director` panel on all seven workspaces, hidden unless the flag is on. Default mode is Guided. Start a project + eight plain-language categories + one next-action button.
- **Intelligence:** deterministic templates. Live AI **BLOCKED** until a verified zero-cost local model exists. No OpenAI/fal/D-ID calls.
- **Workflow:** `idea → intake → plan → script/storyboard → assets/rights → cast/voice/rigging → scene/timeline → preflight → approved_render → rendering → review/revise → export_ready → delivered` plus paused/cancelled/failed/blocked.
- **Actions:** allowlisted. Recommendation is separate from execution. Render/export need a fresh plan-version approval. Paid/publish/checkout/outreach actions return 409.
- **Automatic:** reversible plan/script/storyboard only. Render/export still need approval.
- **Professional:** existing studios stay; Director assists on request. Mode switch preserves the project.
- **Persistence:** JSON sessions under isolated root, owner-scoped. Refresh/resume restores stage, mode, plan version, artifacts, approvals.
- **Migrations:** none against live/shared databases. Disable flag to restore prior behavior.

## 3. Acceptance matrix (synthetic isolated fixtures)

No Magical Forest Adventure materials. Quality: original illustrated **puppet-keyframe** motion (walk cycles, shot fades, camera pan, timed captions, local espeak-ng speech ducked under an original score) + original stills for A08. **Not** photoreal. **Not** phoneme-accurate lip sync. Automatic frame probes are not a substitute for human A/V review.

ffmpeg 6.1.1-3ubuntu5, Pillow, and local espeak-ng. Evidence lives only under `/tmp/amicor-director-v2-evidence-motion` and is **not** committed.

| ID | Category | Fixture | Implemented | Unit/integration | Actual artifact | Technical probe | Human A/V review | Owner acceptance | Hosted validation |
|---|---|---|---|---|---|---|---|---|---|
| A01 | Social media video | Harbor Lamp Co | implemented | tested | isolated MP4+SRT | **45.0s** 540×960 H.264/AAC 8 fps; 3 unique auto frames | NOT RUN | NOT RUN | NOT RUN |
| A02 | Business commercial | Northwind Kettle 15/30/60 | implemented | tested | isolated MP4 variants | **15.0 / 30.0 / 60.0s** 960×540; 3 unique auto frames | NOT RUN | NOT RUN | NOT RUN |
| A03 | Children's story | Pip and the Paper Moon | implemented | tested | isolated MP4+SRT | **180.0s** 960×540 8 fps; 4 unique auto frames | NOT RUN | NOT RUN | NOT RUN |
| A04 | Music video | Copper Rail Trio | implemented | tested | isolated MP4 | **210.0s** 960×540 8 fps; 3 unique auto frames | NOT RUN | NOT RUN | NOT RUN |
| A05 | Original soundtrack | Copper Rail platform WAV | implemented | tested | isolated WAV | **150.0s** PCM s16le 24 kHz | NOT RUN | NOT RUN | NOT RUN |
| A06 | Full-length movie | The Lantern Cartographers, 6×300s | implemented | resume/interrupt tested | isolated 1800.021s MP4 | **1800.021s** 960×540 H.264/AAC; 6 chapter checksums; 7 unique mid-chapter auto frames | NOT RUN | NOT RUN | NOT RUN |
| A07 | Business package | Willow & Pine ZIP | implemented | tested | isolated ZIP | 12 members; 2,101,369 bytes | NOT RUN | NOT RUN | NOT RUN |
| A08 | Image production | Willow & Pine stills | implemented | tested | PNG/JPEG | original illustrated, no AI image provider | NOT RUN | NOT RUN | NOT RUN |

A06 is a local 30:00 illustrated puppet-keyframe encode, not photoreal cinema. Duration is inside ±2s of 1800s. CI still uses short chapter proofs (`NOVA_CREATIVE_DIRECTOR_ACCEPTANCE_SECONDS=2`).

### Full-duration evidence checksums (isolated `/tmp`, not git)

Generated 2026-12-30 locally. Paid provider charges: **false**. Protected project touched: **false**.

| File | Duration | Size (bytes) | SHA-256 |
|---|---|---|---|
| A01-harbor-lamp-social.mp4 | 45.0s | 577737 | `10fd215f069e94bedeec94fe5acaef6ecb897e1bd84ddffcc8d908d42fb9de4f` |
| A01-harbor-lamp-social.srt | — | 223 | `e9adfcb3239514ac052650806abcd3ff1e6bb37f10ebe889ff93973fe3bbee88` |
| A02-northwind-kettle-15s.mp4 | 15.0s | 408916 | `d00e718a2b781cad3d1f0bdd80c7c13ec83ea08ca3007f11ba4cf6a75c77ff4b` |
| A02-northwind-kettle-30s.mp4 | 30.0s | 489834 | `e97ed67bfada2e4622f06eb9583732982bd90769f6d84940c5dedea4fa8d0de1` |
| A02-northwind-kettle-60s.mp4 | 60.0s | 697856 | `e85de329c5f85ab68e7584adba4e5d3266a57e1a6a61c6cd74e52c71765855a8` |
| A02-captions.srt | — | 218 | `1ad60b615ecc9ad81cdea5ee11eece66a54f890b612ee9c86ce6f3d00cbfa80f` |
| A03-pip-paper-moon.mp4 | 180.0s | 2080146 | `ed5c30addaba7cad0e680d0db52808efbfab3f59ade3003098d923045d190344` |
| A03-pip-paper-moon.srt | — | 217 | `8ff3cc27691ed15f7c8c8293f69ac72243cd2c8c65eaaf299bf2e90eb026a734` |
| A04-copper-rail-trio.mp4 | 210.0s | 2261725 | `0095b56ba30ee7b5a9148ad1f471beaa043315df528f893ebbe0cc67302d8dc7` |
| A04-rights.json | — | 176 | `46560e0905e8845c3869fcc985d67e673117ed3e4f82e9113e8c50f15612bfee` |
| A05-copper-rail-platform.wav | 150.0s | 7200044 | `2f8ef8a1d5bbcec2c36d6bd399e631a4902c400d12895331604170a3f4917b10` |
| A05-rights.json | — | 193 | `8e45f5f2adde15c0485b8a5e8f5b1e956b45732635e70d1668bd97b7a77dda46` |
| A06 longform-joined.mp4 | **1800.021s** | 22335602 | `3a9cdd682469e92b76ed1efc62015653e54bfad7abf38a2fed58ce8c8b78a11d` |
| A07-willow-pine-package.zip | — | 2101369 | `a555965737b82a9f36eeaabcc973bdecdd0b6eb418020195e5e9cb3fcaf6b093` |
| A08-character.png | — | 32445 | `b1014f1dbcaa454c6cfd2f10db8f29d300a96e2bef6b2f912545d8310733d570` |
| A08-background.png | — | 35701 | `5626e7e6e78c1cb7bd526fd9b6801204f5edd985cf76c28aec43a1776e4bcbc3` |
| A08-marketing.jpg | — | 113316 | `a3717ea712edf8b7d945fc1202f2299371be15fe482433431b8573f9d93f27d0` |
| A08-rights.json | — | 85 | `6d1c4f471fd54ad8bcc56a7d6a23b7a82df038ce2531e72ad4c236a9b14268d9` |

### Short CI-style proof (2s clips — not claimed as full duration)

| File | Duration | Size (bytes) | SHA-256 |
|---|---|---|---|
| A01-harbor-lamp-social.mp4 (CI-style) | 2.0s | 53965 | `9ccc835928b15b48659a3d9b78d9d94daf4f092be9088eba98035ae95b3f15da` |
| A06 longform-joined.mp4 | 12.021s | 280971 | `a4a260439cd84dea0c78145c8d1dbd679b9e1af4c9052eefe17aa5b871a9bbea` |
| A07 ZIP from 2s members | — | 331381 | `550757326066458e0935bdd0b15f2cecb309288b1a7bcb5fa52c3437dd926009` |

A07 ZIP members (full-duration package): `brand-brief.txt`, `caption/A01-harbor-lamp-social.srt`, `caption/A02-captions.srt`, `image/A08-background.png`, `image/A08-character.png`, `image/A08-marketing.jpg`, `package-manifest.json`, `rights/A08-rights.json`, `video/A01-harbor-lamp-social.mp4`, `video/A02-northwind-kettle-15s.mp4`, `video/A02-northwind-kettle-30s.mp4`, `video/A02-northwind-kettle-60s.mp4`.

## 4. Tests run in this workspace

| Suite | Result |
|---|---|
| `tests/test_nova_creative_director_v2.py` + `_http.py` + `_ui.py` + `_acceptance.py` + `_motion.py` + `_av_corrections.py` + `_library.py` | **110 passed** (isolated media package) |
| `node --test static/nova-creative/director-v2.test.cjs` | **3 passed** |
| `tests/test_nova_finished_video_import.py` + `test_nova_creative_central_assignment.py` + `test_nova_creative_caption_fallback.py` | **15 passed** |
| Human A/V review of puppet-keyframe + score quality | **NOT RUN** (automatic frame probes only) |
| Hosted / staging validation | **NOT RUN** (Release STOP; no deploy) |

CI on this PR: `render-backend-diagnostic.yml` runs Director V2 pytest (including motion) and `director-v2.test.cjs` in a dedicated step **before** Movie Studio tests. Movie Studio encode was not changed. PRs #752/#753 were **not** merged; only a Director-isolated PCM duck/mix idea was copied.

## 5. Blockers

- Live conversational model: **BLOCKED**. Prerequisite: a verified zero-incremental-cost local inference runtime (for example an already-installed included ollama model with no billed tokens). FAL/OpenAI credentials must not be used. Replies stay labeled deterministic templates.
- Photoreal motion / phoneme-accurate lip sync: **BLOCKED**. Illustrated puppet keyframes are implemented and labeled.
- Movie Studio produce: **BLOCKED** by Release STOP (HTTP 409) — unchanged.
- Owner visual/audio acceptance and hosted staging validation: **NOT RUN** (no deploy).
- Sales/checkout/catalog: **not activated** (planning ranges only).

## 6. Rollback

1. Leave `NOVA_CREATIVE_DIRECTOR_V2_ENABLED` unset/false (default). UI stays hidden; APIs return 409 FEATURE_DISABLED.
2. Do not deploy this branch. PR #751 remains the Movie Studio candidate at `20b66f25`. This branch does not modify `cursor/creative-studio-v3-unified-dbe7`.
3. Isolated Director files live only under `NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT` / `/tmp/amicor-director-v2-*`. Delete that tree to drop review sessions. No Creative Studio media root is used.
4. No database migration to reverse.

## 7. Staging plan (do not execute)

Target existing staging service only after independent owner review. Rollback revision: `eeccf61812dbb29462ac4ac23b8e4308188cf7b0` for full seven-workspace rollback, or the live Render commit to undo only this candidate. Stop conditions: protected-project ambiguity, shared DB risk, spend risk, Release STOP bypass.

## 8. Cost

**$0 incremental.** No provider API calls, no credit purchase, no new infrastructure, no parallel paid agents, no billing change. Local ffmpeg + Pillow only. pip install of existing `backend/requirements.txt` into the user site was used so pytest could run; no paid package.

## 9. Owner decisions still required

- Visual/audio acceptance of illustrated puppet-keyframe motion + original score (not photoreal).
- Whether a live model may ever be enabled (would be billable — stop before that).
- Staging/production remain unauthorized until Saye and Sherita independently review.

## 10. Bugbot round 2 (this turn)

Review comments on `5e1ce06e` addressed on this branch:

- Long-form chapter resume now requires a `plan_key` fingerprint (title, duration, chapter count, character names). Title/cast/duration changes rebuild instead of joining the previous stills.
- `update_plan` caps `duration_seconds` (movie 1800s, other categories at the category default). Preview overlay also caps non-movie duration to the fixture.
- Reused Studio projects call `update_project` with the current title/type/audience.
- Story captions scale to the encoded duration (full-duration 40/90/150 preserved).
- Invalid character colors fall back instead of aborting `int()`.

## 11. Bugbot round 3 (this turn)

Review comments on `05244cf8` addressed on this branch:

- Plan duration caps are the longest supported local length (social/commercial 60s, story 180s, music 210s), not the category default. 99999 still cannot start an unbounded encode.
- Missing Studio projects (`NOT_FOUND`) are recreated; other update failures return `STUDIO_UPDATE_FAILED` instead of a false success.
- Long-form `plan_key` includes character colors, width, and height. Joined output stores that fingerprint and is not resumed when it does not match.
- Default story (180s) and music (210s) plans overlay onto preview duration instead of the shorter fixture lengths.

## 12. Bugbot round 4 (this turn)

- A plan change now clears persisted chapters as well as `joined`, and each verified chapter stores `plan_key`. A retry after a failed rebuild cannot reuse stills from the previous color or resolution.

## 13. Consolidated completion (this run)

Continued on `cursor/creative-studio-v2-director-a35a` from `7544b42d8ecaa1d87f00271a0fd5b40e9366ca8d`. Same isolated branch. Magical Forest Adventure untouched. Release STOP ACTIVE. Flag default OFF. $0 incremental spend.

### What changed

- Timed puppet-keyframe encoder (`director_motion.py`) replaced held-still ffmpeg loops for Director previews. Mouth cues are timed caption windows + oscillation, not phoneme lip sync.
- Score/speech ducking is isolated in `mix_score_and_speech` (Movie Studio files were not edited). Audio is padded to the planned duration so `-shortest` cannot truncate picture.
- Deterministic Director intents: shorten/lengthen scene, remember preference, missing/next-action guidance, injection refusal, stale-approval invalidation. Live AI remains **BLOCKED**.
- Director HTTP is authenticated-Nova / `user_id` tenant-scoped (not owner-email gated). Enterprise report is tenant-safe and simulated unless `live_round_trip=true`.
- Long-form chapters use the motion encoder. Interrupt/resume test deletes only the missing chapter. A06 1800.021s join is on disk under `/tmp/amicor-director-v2-evidence-motion/artifacts/movie/a06/`.

### A06 chapter checksums (300s each)

| Chapter | SHA-256 |
|---|---|
| chapter-01 | `9887860156525710c6e9a6835d10e4c62853227dca4be1d4797e14016f33769c` |
| chapter-02 | `7fe09c4972f3fc7787c0504f976def348ba03c40025d3297c189fead0586db3f` |
| chapter-03 | `253bfdc517c2a4515e8caff8ece40cacabcecadca4348eb53b9f8ef9e5c6f9fd` |
| chapter-04 | `841d081b1f5fd73200f51cb1a70229e1bff88f30f3b6c9a5cfe7308c4726b514` |
| chapter-05 | `d141129abd084fbf12c1e821aa625fbe5dda785bbcb9d1dc2f132282af9b6701` |
| chapter-06 | `0a9600306e8fe234f00a5522b8c37ace646f0292ceae18a9a59c178d10fbc29a` |

Resume: delete a later chapter file and re-run `render_or_resume_longform(..., resume=True)` on the same work directory. Plan-key mismatch still rebuilds.

### Customer / security

Two fictional customer identities (`customer-a@amicor.test`, `customer-b@amicor.test`) cannot read each other's sessions or enterprise rows. Path traversal artifact names 404/403. Prompt injection is stored as chat but does not mutate the plan. Sessions reload from the isolated JSON store after a new `CreativeDirector()` instance.

### Honest limitations

Puppet animation is geometric 8–10 fps 2D, not photoreal. Lip sync is not claimed. Human A/V review is **NOT RUN**. Automatic unique-frame probes distinguish motion from a slideshow; they do not certify entertainment quality. No public commercial readiness.

## 14. Bugbot round 5 (this turn)

Review comments on `54debbc0` addressed on this branch:

- Scene lengthen/shorten now sums `duration_seconds` (filling missing rows from the plan total) and clamps the edited scene so the plan stays at or under `plan_duration_cap`.
- After a plan mutation, `next_action` returns to `create_project` / `acknowledge_rights` / `validate_missing` instead of skipping to `start_local_preview`.
- `start_local_preview` re-checks rights acknowledgment and a private Studio project id.
- Motion frames paint at most six characters. Preview fixtures keep the full planned list. The extras label is a separate width-safe line (`+N more planned` on vertical frames), not a suffix that clips off the shot line. Extra names stay on the plan, not dropped from storage.

## 15. Staging-readiness integration review (this run)

**Review candidate only. Do not merge or deploy. Release STOP remains ACTIVE. Flag default OFF.**

| Item | Value |
|---|---|
| Integration branch | `cursor/creative-studio-v2-staging-review-a35a` |
| Based on | exact PR #753 head `58a9d4ab8f89894a619006709ffc914368399236` |
| Applied | PR #754 `09dfab873b8591f7be3ef20cbc8fb830e69d8b81` (no-ff merge; both histories preserved) |
| Also contains | PR #752 `0130c28fbbc982879b3147fd52e3aa16473e6293` (ancestor of #753) |
| Divergence of #754 vs #753 | `20b66f258d0347c9d91958f18cc0243ed733e6c1` (PR #751). #754 never received the six live encoder/audio fixes. This integration branch has both. |
| Existing PRs | **not merged, not force-pushed** |
| Magical Forest Adventure | untouched; protected IDs refused before any Studio lookup |
| Spend | **$0 incremental** |

### Isolation

Director HTTP no longer calls `get_service(db)` or `Depends(get_db)`. Mutating Director routes require:

- `NOVA_CREATIVE_DIRECTOR_ISOLATED_REVIEW=true`
- `NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT` (dedicated subdirectory; not Creative media roots, not `/`, not `/tmp`)
- SQLite file `NOVA_CREATIVE_DIRECTOR_ISOLATED_SQLITE` or `{root}/fictional-studio.sqlite` **under** that root
- Media `NOVA_CREATIVE_DIRECTOR_ISOLATED_MEDIA` or `{root}/media` **under** that root

Missing config → `409 ISOLATED_REVIEW_REQUIRED`. Overlap with Creative media / `DATABASE_URL` sqlite → `403 SHARED_STORAGE_REFUSED`. Flag off → `409 FEATURE_DISABLED` (legacy). Movie Studio / other Studio routers are unchanged and still use the application DB.

### Shared-DB startup risk (do not ignore)

1. **This review candidate must not be pointed at hosted Studio `DATABASE_URL`.** FastAPI still boots other routes (Movie Studio, Creative Studio) against `DATABASE_URL`. Only Director V2 HTTP is fail-closed off that session.
2. If isolated env vars are **unset** and the flag is **on**, Director HTTP now **409s** instead of writing to the hosted Studio DB. That is the intended fail-closed behavior. Previously `_director(db) -> get_service(db)` would have used the request Session.
3. Existing staging `nova-studio-validation-350` at `0130c28f` (#752) does **not** include Director V2. Do not deploy this branch onto that service from this agent. Rollback deployment if someone later deploys anyway: `dep-dcq3t6rl550s73aeahfg`.
4. Pytest `reset_store_for_tests()` / `ensure_nova_creative_schema()` without an engine still target the process `DATABASE_URL`. Never run Director tests with the hosted Studio URL.

### Safe staging rehearsal ($0, instructions only — do not execute from this agent)

Use a **disposable local process**, not `nova-studio-validation-350`:

```
cd backend
export TESTING=true
export DATABASE_URL=sqlite:////tmp/amicor-director-v2-rehearsal/app-boot.sqlite
export NOVA_CREATIVE_DIRECTOR_V2_ENABLED=true
export NOVA_CREATIVE_DIRECTOR_ISOLATED_REVIEW=true
export NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT=/tmp/amicor-director-v2-rehearsal/isolated
export NOVA_CREATIVE_DIRECTOR_ISOLATED_SQLITE=/tmp/amicor-director-v2-rehearsal/isolated/fictional-studio.sqlite
export NOVA_CREATIVE_DIRECTOR_ISOLATED_MEDIA=/tmp/amicor-director-v2-rehearsal/isolated/media
unset NOVA_CREATIVE_MEDIA_DIR
unset NOVA_CREATIVE_MOVIE_PRIVATE_DIR
# Do not export hosted postgres URLs. Do not hit nova-studio-validation-350.
# Then run the existing pytest files listed in render-backend-diagnostic.yml
# Director V2 + Movie validation corrections only. Fictional fixtures only.
```

Stop if isolated sqlite would equal `DATABASE_URL`, if a protected title/id appears, or if any paid provider flag is on.

### Quality honesty

Technical acceptance (pytest, isolated HTTP contracts, encoder/audio/long-form unit tests) is **not** human A/V approval, not a final movie, and not a release. Illustrated puppet keyframes are not photoreal. Live AI stays BLOCKED. Previous eight fictional artifacts under `/tmp/amicor-director-v2-evidence-motion` were not regenerated unless a targeted regression required it.

## 16. Isolated media library (this completion package)

**Review candidate only. Do not merge or deploy. Release STOP ACTIVE. Flag default OFF. $0 incremental. A01/A06/A07 technical evidence was not regenerated.**

Director V2 now has an owner-scoped isolated media adapter (`director_library.py`) that copies Studio ingest/ownership patterns onto isolated session storage. It never calls `get_service`, `Depends(get_db)`, or `SessionLocal`. Uploads live under `{isolated_media}/{owner}/{session}/library/`.

| Gate | Result |
|---|---|
| Imported product still composited (Northwind kettle, original geometric still) | PASS (technical) — `render_mode=imported_still_composite`, `quality_class=user_imported` |
| Draft Harbor / Northwind without import | PASS — labeled `draft_placeholder` / puppet-keyframe; not claimed as cinematic |
| Professional mode without imported media | PASS — `MEDIA_REQUIRED` remedy, next action `assign_media` |
| Assigned still then deleted | PASS — `MEDIA_UNUSABLE` with replacement guidance |
| Owner/tenant library isolation | PASS — other principal 404s on session and library download |
| Flag OFF library POST | PASS — `FEATURE_DISABLED` |
| Unauthorized ingest | PASS — `RIGHTS_REQUIRED` |
| Imported soundtrack | PASS (technical) — user-imported WAV, synthetic score skipped |
| Magical Forest / Mahyen / Issa / Yeawon / 16 recordings | PASS — not referenced, not ingested |
| Human commercial A/V review | **NOT TESTED** |
| Owner visual acceptance | **NOT TESTED** |
| Hosted / staging validation | **NOT TESTED** (no deploy) |
| Full 30-minute customer-quality movie | **NOT TESTED** / pending — reuse A06 puppet-keyframe evidence; short imported chapters only at $0 |

A/B rehearsal: the same Northwind commercial fixture with an imported kettle still vs the unlabeled-import draft. Technical difference is `user_imported` + kettle pixels in `imported-poster.png` vs `draft_placeholder` puppet keyframes. That is not human entertainment-quality approval.

HTTP: `POST /api/nova/creative/director/v2/sessions/{id}/library` (multipart) and `GET .../library/{asset_id}`. UI: `#director-v2-library` strip with role, rights checkbox, and quality label. Cache-bust `director-v2-20261230i`.

## 17. Library ingest gates (Bugbot on `71f5837a`, local patch)

**Review candidate only. Do not merge or deploy. Autofix not used. A01/A06/A07 not regenerated.**

| Issue | Fix |
|---|---|
| Professional import left preview blocked | Successful ingest/assign runs `_refresh_media_gate` so `next_action` becomes `start_local_preview` |
| Import during preview treated as current | Ingest/assign while `stage=rendering` bumps `preview_epoch` |
| Role reassignment left stale bindings | Kind/suffix check; previous role unbound; plan keys re-bound |
| Stale `library_hint` | Cleared when `recommended_media` is empty |
| Unreadable audio/footage accepted | ffprobe after write; `MEDIA_UNUSABLE` deletes the bytes |
| Long filenames lost extensions | Stem truncated to 72; suffix kept |
| Footage ignored duration/mix | `-stream_loop -1`, explicit `-map 0:v:0` / `-map 1:a:0`, no `-shortest` |
| Movie preview ignored footage | Footage + narration passed through longform; `render_mode=imported_footage_composite` when footage is present |
| Image export copied stills raw | `compose_imported_poster` for character/background/marketing stills |
| Imported audio suppressed dialogue | `skip_speech` only for music_video / original_soundtrack; commercial keeps speech + score |
| Unbounded upload buffer | Chunked read with per-role `max_bytes`; HTTP 413 `MEDIA_TOO_LARGE` |

Local pytest: Director V2 suite **115 passed** (library + HTTP + UI + acceptance + motion + AV). Node director tests also run. Human A/V review remains **NOT TESTED**.

## 18. Library follow-up (Bugbot on `760034d6`, local patch)

**Review candidate only. Do not merge or deploy. Autofix not used.**

| Issue | Fix |
|---|---|
| All `DirectorMediaError` returned as `MEDIA_UNUSABLE` | Pass through `exc.code`. Cancelled/superseded preview returns the kept-edits result instead of a media error |
| Media refresh rewound review/export/delivery | `_refresh_media_gate` runs `_validate_missing` on `preflight` and `approved_render` only. Review/export/delivery/rendering keep `stage`. Professional reassignment off a qualifying role returns to `assign_media` |
| Import left `stage_board` stale | `ingest_library` rebuilds `stage_board` after the gate |
| Imported MP3/M4A failed speech mix | `ensure_pcm_wav` decodes to PCM before `mix_score_and_speech` |

Local pytest after this patch: **118 passed**.
