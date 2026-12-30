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
- **Intelligence:** deterministic templates. Label: not live model intelligence. No OpenAI/fal/D-ID calls.
- **Workflow:** `idea → intake → plan → script/storyboard → assets/rights → cast/voice/rigging → scene/timeline → preflight → approved_render → rendering → review/revise → export_ready → delivered` plus paused/cancelled/failed/blocked.
- **Actions:** allowlisted. Recommendation is separate from execution. Render/export need a fresh plan-version approval. Paid/publish/checkout/outreach actions return 409.
- **Automatic:** reversible plan/script/storyboard only. Render/export still need approval.
- **Professional:** existing studios stay; Director assists on request. Mode switch preserves the project.
- **Persistence:** JSON sessions under isolated root, owner-scoped. Refresh/resume restores stage, mode, plan version, artifacts, approvals.
- **Migrations:** none against live/shared databases. Disable flag to restore prior behavior.

## 3. Acceptance matrix (synthetic isolated fixtures)

No Magical Forest Adventure materials. Quality: local original illustrated stills + original synthesized scores. **Not** photoreal motion or photoreal lip sync.

ffmpeg 6.1.1-3ubuntu5 and Pillow were already present. Evidence lives only under `/tmp/amicor-director-v2-evidence*` and is **not** committed.

| ID | Category | Fixture | Implemented | Unit/integration | Actual artifact | Technical probe | Human A/V review | Owner acceptance | Hosted validation |
|---|---|---|---|---|---|---|---|---|---|
| A01 | Social media video | Harbor Lamp Co | implemented | tested | isolated MP4+SRT | **45.0s** 540×960 H.264/AAC | NOT RUN | NOT RUN | NOT RUN |
| A02 | Business commercial | Northwind Kettle 15/30/60 | implemented | tested | isolated MP4 variants | **15.0 / 30.0 / 60.0s** 960×540 | NOT RUN | NOT RUN | NOT RUN |
| A03 | Children's story | Pip and the Paper Moon | implemented | tested | isolated MP4+SRT | **150.0s** 960×540 | NOT RUN | NOT RUN | NOT RUN |
| A04 | Music video | Copper Rail Trio | implemented | tested | isolated MP4 | **180.0s** 960×540 | NOT RUN | NOT RUN | NOT RUN |
| A05 | Original soundtrack | Copper Rail platform WAV | implemented | tested | isolated WAV | **150.0s** PCM s16le 24 kHz | NOT RUN | NOT RUN | NOT RUN |
| A06 | Full-length movie | The Lantern Cartographers, 6 chapters | adapter implemented | resume/join tested | **BLOCKED** for real 1800s | **12.021s** joined proof (±2s of 12s target) | NOT RUN | NOT RUN | NOT RUN |
| A07 | Business package | Willow & Pine ZIP | implemented | tested | isolated ZIP | 12 members; 2,563,218 bytes from full-duration members | NOT RUN | NOT RUN | NOT RUN |
| A08 | Image production | Willow & Pine stills | implemented | tested | PNG/JPEG | original illustrated, no AI image provider | NOT RUN | NOT RUN | NOT RUN |

A06 honest status: the segmented encoder, checksum resume, and join exist. A true 1,800-second encode is a long local ffmpeg job. This review candidate does **not** claim a 30-minute MP4. CI uses a short two-chapter proof. Adapter is ready to resume at 300s chapters without touching Magical Forest Adventure.

### Full-duration evidence checksums (isolated `/tmp`, not git)

Generated 2026-12-30 locally. Paid provider charges: **false**. Protected project touched: **false**.

| File | Duration | Size (bytes) | SHA-256 |
|---|---|---|---|
| A01-harbor-lamp-social.mp4 | 45.0s | 810254 | `5287fead0fd7a4224feb0d64ab61962a0580b3c1b217ed521cc5fdd305868edd` |
| A01-harbor-lamp-social.srt | — | 151 | `478588d63b7b5fbb32c3196ded94abeb3edac57e2279e7d1a7b316b9e481f9bc` |
| A02-northwind-kettle-15s.mp4 | 15.0s | 268177 | `912716541875a8d996f0851e8e02f40941953487df9561e0b99783193f76c044` |
| A02-northwind-kettle-30s.mp4 | 30.0s | 535207 | `0bb15517e8e6914bfe677e2e98ced3387109932c5d5a855beab0b547e67f17f6` |
| A02-northwind-kettle-60s.mp4 | 60.0s | 1049311 | `973a3cfd0549451c62fc2d2b1cb173a43d550db1aa778c5fa43557df27d6f880` |
| A02-captions.srt | — | 150 | `bd3380413832180bcdd2d1d27b04ba8533d941448dd6e6fdac562be6226f3603` |
| A03-pip-paper-moon.mp4 | 150.0s | 2624357 | `b376ac9d0a0c6e88621f3e3134db6231a63ac7d536e3d6b1384702e0d303e958` |
| A03-pip-paper-moon.srt | — | 242 | `a94f2f058267219982aea358b8084918893ea357b5e6f6d70269cbaf6b49f524` |
| A04-copper-rail-trio.mp4 | 180.0s | 3212761 | `054fab8b630d8fcd7f3b193e13d6277819daf18fb8025a08416790de69957c89` |
| A04-rights.json | — | 176 | `46560e0905e8845c3869fcc985d67e673117ed3e4f82e9113e8c50f15612bfee` |
| A05-copper-rail-platform.wav | 150.0s | 7200044 | `2f8ef8a1d5bbcec2c36d6bd399e631a4902c400d12895331604170a3f4917b10` |
| A05-rights.json | — | 193 | `8e45f5f2adde15c0485b8a5e8f5b1e956b45732635e70d1668bd97b7a77dda46` |
| A07-willow-pine-package.zip | — | 2563218 | `c58042dccb60153d422d847efd5601cf3e00a3e5c17e6989cb745d593817ea8e` |
| A08-character.png | — | 32445 | `b1014f1dbcaa454c6cfd2f10db8f29d300a96e2bef6b2f912545d8310733d570` |
| A08-background.png | — | 35701 | `5626e7e6e78c1cb7bd526fd9b6801204f5edd985cf76c28aec43a1776e4bcbc3` |
| A08-marketing.jpg | — | 113316 | `a3717ea712edf8b7d945fc1202f2299371be15fe482433431b8573f9d93f27d0` |
| A08-rights.json | — | 85 | `6d1c4f471fd54ad8bcc56a7d6a23b7a82df038ce2531e72ad4c236a9b14268d9` |

### Short CI-style proof (2s / 12s join — not claimed as full duration)

| File | Duration | Size (bytes) | SHA-256 |
|---|---|---|---|
| A01-harbor-lamp-social.mp4 (CI-style) | 2.0s | 53965 | `9ccc835928b15b48659a3d9b78d9d94daf4f092be9088eba98035ae95b3f15da` |
| A06 longform-joined.mp4 | 12.021s | 280971 | `a4a260439cd84dea0c78145c8d1dbd679b9e1af4c9052eefe17aa5b871a9bbea` |
| A07 ZIP from 2s members | — | 331381 | `550757326066458e0935bdd0b15f2cecb309288b1a7bcb5fa52c3437dd926009` |

A07 ZIP members (full-duration package): `brand-brief.txt`, `caption/A01-harbor-lamp-social.srt`, `caption/A02-captions.srt`, `image/A08-background.png`, `image/A08-character.png`, `image/A08-marketing.jpg`, `package-manifest.json`, `rights/A08-rights.json`, `video/A01-harbor-lamp-social.mp4`, `video/A02-northwind-kettle-15s.mp4`, `video/A02-northwind-kettle-30s.mp4`, `video/A02-northwind-kettle-60s.mp4`.

## 4. Tests run in this workspace

| Suite | Result |
|---|---|
| `tests/test_nova_creative_director_v2.py` + `_http.py` + `_ui.py` + `_acceptance.py` | **40 passed** (Bugbot round 4; 42.52s) |
| `node --test static/nova-creative/director-v2.test.cjs` | **3 passed** |
| `tests/test_nova_creative_movie_studio.py` + `tests/test_nova_creative_v3_unified.py` | **54 passed** (legacy subset, `--maxfail=5`) |
| Human A/V review of illustrated still+score quality | **NOT RUN** |
| Hosted / staging validation | **NOT RUN** (Release STOP; no deploy) |

CI on this PR: `render-backend-diagnostic.yml` runs Director V2 pytest and `director-v2.test.cjs` in a dedicated step after Movie Studio tests, so a Movie Studio audio flake cannot skip Director evidence. Movie Studio encode was not changed.

## 5. Blockers

- Live conversational model: **BLOCKED** (zero incremental spend; templates only).
- Photoreal motion / photoreal lip sync: **BLOCKED** (`GENUINE_MOTION_AVAILABLE_WITHOUT_SPEND=false`).
- Movie Studio produce: **BLOCKED** by Release STOP (HTTP 409) — unchanged.
- A06 30:00 export: **BLOCKED** pending a verified 1800s artifact; adapter is ready to resume.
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

- Visual/audio acceptance of illustrated still + original score (not photoreal).
- Whether A06 1800s local encode should be run later (zero extra spend, long ffmpeg).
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
