# Creative Studio V2 — owner acceptance quality pass (2026-12-31)

**Review candidate only. Release STOP remains ACTIVE. Do not merge, deploy, publish, or spend.**

Private owner review for Saye and Sherita. This is not a finished 30-minute movie, not photoreal animation, not phoneme-accurate lip sync, and not Magical Forest Adventure or AMICOR Kids Letters Come Alive.

## 1. Baseline and ancestry

| Item | Value |
|---|---|
| Authorized review branch | `amicor/creative-studio-v2-camera-safety-review` |
| PR #755 baseline | `1822b1d95861610eba7306e3ce0e0fb10125aa1f` (`cursor/creative-studio-v2-staging-review-a35a`) |
| Camera correction preserved | `938b7b9a0ee54069f491f87f8d6fc7c348a11980` |
| Segment-duration / seam correction preserved | `6fac7b63c691fc0d43ed3820b6844138d2c95af0` |
| Parent of this quality-pass commit | `6fac7b63` (verified ancestor of both corrections and #755) |
| Staging | PR #752 / `0130c28f` **untouched** |
| Rollback deployment id | `dep-dcq3t6rl550s73aeahfg` **untouched** |
| Force push / merge / deploy | **not done** |
| Paid API / new services / metered CI dispatch | **not done** (`[skip ci]` on this commit) |
| Director V2 default | **OFF** |
| Release STOP | **ACTIVE** |
| Spend | **$0 incremental** |

Ancestry check run on this workspace:

```bash
git merge-base --is-ancestor 1822b1d95861610eba7306e3ce0e0fb10125aa1f HEAD
git merge-base --is-ancestor 938b7b9a0ee54069f491f87f8d6fc7c348a11980 HEAD
git merge-base --is-ancestor 6fac7b63c691fc0d43ed3820b6844138d2c95af0 HEAD
```

All three returned success before this quality-pass commit.

## 2. What changed (root cause, not cosmetics)

1. **Size-aware six-character staging.** Puppets no longer share one ground line with ±8% travel. `safe_cast_slots` places up to six bodies in 1–2 rows, scales by `relative_height`, keeps heads/feet out of title/caption bars, and nudges remaining overlaps. Background may pan; bodies stay in lanes.
2. **Speaker-matched captions and mouths.** Captions of the form `Name: line` drive who is speaking. Timed speech cues keep the speaker prefix. Burned captions now use those timed cues, not the unaligned plan text. Prompt overlay no longer replaces an attributed first line.
3. **Truthful audio labels.** espeak-ng missing returns `missing_capability`. Mixes are labeled `synthetic_narration`, `imported_recorded`, or `instrumental_only`. `lip_sync` and `phoneme_accurate` stay false. Missing assigned artwork raises `ASSET_MISSING` instead of drawing a generic substitute.
4. **Kids Letters + Magical Forest guard.** Titles, fragments, and metadata flags now also freeze **AMICOR Kids Letters Come Alive**. Fixtures stay fictional (Harbor Tide Lesson, Pip, Harbor Lamp, etc.).
5. **Owner-only rehearsal copy.** `rehearsal_copy` / `rehearsal_rollback` copy JSON plans of fictional sessions into distinct IDs with locked checksums. Binary / family media is not copied. Protected titles are refused. Rollback deletes only the rehearsal folder.
6. **Movie imported-cast overlap.** Overlap nudge tightened from 35% to 8% with repeated passes.

## 3. Files changed

- `backend/app/core/nova/creative_studio/director_motion.py`
- `backend/app/core/nova/creative_studio/director_library.py`
- `backend/app/core/nova/creative_studio/director_protect.py`
- `backend/app/core/nova/creative_studio/director_rehearsal.py` *(new)*
- `backend/app/core/nova/creative_studio/director.py`
- `backend/app/core/nova/creative_studio/director_acceptance.py`
- `backend/app/core/nova/creative_studio/movie_render.py`
- `backend/tests/test_nova_director_safe_staging.py` *(new)*
- `backend/tests/test_nova_director_rehearsal.py` *(new)*
- `backend/tests/test_nova_creative_director_v2.py`
- `backend/tests/test_nova_creative_director_v2_acceptance.py`
- `docs/verification/creative-studio-v2-owner-acceptance-2026-12-31.md` *(this file)*

No Magical Forest / Kids Letters media, no family identifying details, and no `backend/static/generated/` artifacts were committed.

## 4. Independently reproducible commands ($0)

Existing included tools only: local Python, pytest, ffmpeg, ffprobe, espeak-ng, node. **Do not** dispatch GitHub Actions unless the owner later authorizes the already-configured `render-backend-diagnostic.yml` Director V2 step (no extra seats or paid runners). This commit uses `[skip ci]`.

```bash
# From repo root. Isolated fictional storage only.
export TESTING=true
export NOVA_CREATIVE_DIRECTOR_V2_ENABLED=true
unset NOVA_CREATIVE_DIRECTOR_ISOLATED_REVIEW
unset NOVA_CREATIVE_MEDIA_DIR

python3 -m pytest -q \
  backend/tests/test_nova_director_safe_staging.py \
  backend/tests/test_nova_director_rehearsal.py \
  backend/tests/test_nova_creative_director_v2.py \
  backend/tests/test_nova_creative_director_v2_http.py \
  backend/tests/test_nova_creative_director_v2_ui.py \
  backend/tests/test_nova_creative_director_v2_acceptance.py \
  backend/tests/test_nova_creative_director_v2_motion.py \
  backend/tests/test_nova_creative_director_v2_av_corrections.py \
  backend/tests/test_nova_creative_director_v2_library.py \
  backend/tests/test_nova_creative_director_v2_imported_layout.py \
  backend/tests/test_nova_movie_camera_safe_cast.py \
  backend/tests/test_nova_director_seam_clock.py \
  backend/tests/test_nova_movie_validation_corrections.py

cd backend && node --test static/nova-creative/director-v2.test.cjs static/nova-creative/director-v2-lifecycle.test.cjs
```

### Actual counts from this workspace (2026-12-31)

| Suite | Result |
|---|---|
| Staging + rehearsal + Director V2 + camera + seam + motion + acceptance + imported layout + AV corrections | **115 passed**, 36 camera subtests |
| HTTP + UI + library + movie validation | **75 passed** |
| Caption-overlay follow-up (`safe_staging` after attributed-caption fix) | **9 passed** |
| `node --test` Director V2 | **9 passed** |
| Human audiovisual quality | **NOT_RUN** |
| Owner cinematic acceptance | **NOT_RUN** |
| Hosted / staging / public | **NOT_RUN** |
| Metered CI | **NOT_RUN** |

Automated technical checks are **not** human A/V approval.

## 5. Acceptance matrix A–G

Short local encodes used `NOVA_CREATIVE_DIRECTOR_ACCEPTANCE_SECONDS=4`. That is a technical fixture, **not** a 90-second cartoon or a 30-minute movie. Artifacts live only under `/tmp/amicor-director-v2-owner-acceptance-2026-12-31` and are **not** in git.

| Cat | Required | Technical | Human A/V | Owner | Notes |
|---|---|---|---|---|---|
| A | UI / AI Director / lifecycle | **PASS** | NOT_RUN | NOT_RUN | Guided/automatic/professional, cancel/pause/retry, tenant isolation, paid/publish 409, Release STOP. Intelligence remains labeled **deterministic templates**. Live AI **BLOCKED**. |
| B | Six-character 90s educational cartoon | **PASS (4.0s technical)** | NOT_RUN | NOT_RUN | Harbor Tide Lesson, six distinct fictional cast, speaker-matched SRT, synthetic narration via espeak-ng, original buoy SFX. **Not** 90s cinema. |
| C | Six-chapter ~1800s movie | **PASS (12.128s / 6 chapters)** | NOT_RUN | NOT_RUN | Seam clock + resume path. **1800s customer cinema NOT_RUN** at $0 this pass. |
| D | Original soundtrack WAV+MP3 | **PASS (4.0s / 4.032s)** | NOT_RUN | NOT_RUN | PCM s16le WAV + libmp3lame MP3, decode OK, clipping false. Not a finished score album. |
| E | Music video + beat cues | **PASS (4.0s technical)** | NOT_RUN | NOT_RUN | Original instrumental; rights JSON says no licensed catalog. **No authorized singing vocals.** |
| F | 15/30/60 commercials | **PASS (paths; duration capped to 4s)** | NOT_RUN | NOT_RUN | Three named variants encoded. Full 15/30/60 lengths **NOT_RUN** this pass. |
| G | Library / ZIP / persistence | **PASS** | NOT_RUN | NOT_RUN | Willow ZIP + Image Studio stills. Image Studio / social formats unchanged. |

### Fresh artifact probes (not placeholders)

| File | Duration | Resolution / format | Streams | Decode | SHA-256 |
|---|---|---|---|---|---|
| `B2/.../B01-harbor-tide-lesson.mp4` | 4.0s | 960×540 h264 | aac 48 kHz stereo | OK | `6ae5fb648ae59b2d25c5a25bc53ff72047bd565a6178aafb6ddaa665f8f760ef` |
| `B2/.../B01-harbor-tide-lesson.srt` | — | speaker-matched | — | — | `6c716c3dd242e9e6c32e73e11a76c678cda241ad285e30d959b7e7844211da8f` |
| `B2/.../B01-harbor-tide-lesson-buoy.wav` | 1.0s | pcm_s16le 24 kHz | instrumental SFX | OK | `8fa02555521b87083cee63e3468fc3554f10a6e476a2269086d831d001640096` |
| `C/longform-joined.mp4` | 12.128s | 960×540 h264, tbase 1/10240 | aac stereo | OK | `27b0b9f944f6f7c79fcb0f0d318dd8c2f799555761669c5b66469f7fa6abbb12` |
| `D/.../A05-copper-rail-platform.wav` | 4.0s | pcm_s16le 48 kHz | — | OK | `ae94e6696017efe7e67390f33c746d363a9d8f089b027874b74727ee990138a7` |
| `D/.../A05-copper-rail-platform.mp3` | 4.032s | mp3 48 kHz | — | OK | `247ba023c7c28c71690f8f742d02af74c413e51c6c8d978bdf0fb20f2ce60887` |
| `E/.../A04-copper-rail-trio.mp4` | 4.0s | 960×540 | h264+aac | OK | `6f4c6f6fb6ad317c081febe4d91c368a33d0c25f311dacedc481fb760097fe9b` |
| `A/.../A01-harbor-lamp-social.mp4` | 4.0s | 540×960 | h264+aac | OK | `9d0ff910184a9e5ad3182cdca5ce962bc54e6e49c31878c960248a600ec45d07` |
| `F/.../A02-northwind-kettle-15s.mp4` *(also 30s/60s names; 4.0s cap)* | 4.0s | 960×540 | h264+aac | OK | `f7fde499f571fc785cb1dc62706598934458cb91e60ece29c450b7153775a537` |
| `G/.../A07-willow-pine-package.zip` | — | ZIP | — | — | `ec03a0467d271dbb7afb2c06e636846f76c4433dcda544e201718ef8efb56b8d` |
| `IMG/.../A08-character.png` | — | PNG | — | — | `b1014f1dbcaa454c6cfd2f10db8f29d300a96e2bef6b2f912545d8310733d570` |

B SRT evidence (spoken lines, not prompt text):

```
Mira Quill: Six buoys mark the harbor path.
Theo Reed: Count with me: one, then two.
Nia Lamp: Three sits by the quiet dock.
Calder Finch: Four leans toward the channel.
Remy Cole: Five is the last red mark.
Lina Reed: Six, and the lesson is done.
```

Voice on B: `synthetic_narration` (espeak-ng present). Not recorded vocals. Not singing.

## 6. Fail-closed checks

| Check | Result |
|---|---|
| Magical Forest title / Mahyen+Issa forest | refused |
| Kids Letters Come Alive title / metadata | refused |
| Paid generation / publish / checkout / deploy actions | 409 `AUTHORIZATION_BLOCKED` |
| Release STOP lift | 409 `RELEASE_STOP` |
| Missing assigned character artwork | 409 `ASSET_MISSING` (no generic substitute) |
| espeak-ng absent | `missing_capability=espeak-ng`; silence not labeled as singing |
| Rehearsal without env authorization | `REHEARSAL_UNAUTHORIZED` |
| Rehearsal of protected title | `PROTECTED_PROJECT` |
| Rehearsal other-owner | `REHEARSAL_OWNER_MISMATCH` |
| Rehearsal rollback | deletes copy folder only; source session id/title unchanged |
| Tenant isolation | owner-b cannot see owner-a projects (existing tests) |

## 7. Later private owner import (family productions) — do not run now

This implementation **did not** read, copy, upload, or checksum Magical Forest Adventure or Kids Letters Come Alive media. Do that only after a separate owner authorization, off git/CI, on a private machine.

Exact later steps:

1. Keep `NOVA_CREATIVE_DIRECTOR_V2_ENABLED` off in production until separately authorized.
2. Put the real project IDs in `NOVA_CREATIVE_PROTECTED_PROJECT_IDS` on the private runtime **before** any shared-store work.
3. Confirm Magical Forest and Kids Letters still 403 on Director actions.
4. On an **isolated review machine only**, set `NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT` to a private directory that is not a Creative media root.
5. Set `NOVA_CREATIVE_DIRECTOR_REHEARSAL_AUTHORIZED=true` only for that machine and only while the owner is present.
6. Create a **fictional** rehearsal copy first (`authorize_owner_rehearsal=true`, `confirm_fictional_only=true`). Verify checksums. Rollback.
7. Only then, in a later authorized session, import family media into the **existing** protected project IDs using the existing private Movie Studio library — never through git, CI logs, or a new provider.
8. Do not duplicate those IDs. Do not upload family media to a rehearsal folder. Rehearsal remains JSON-only.

## 8. First-test readiness checklist

- [x] Review branch ancestry includes #755 + camera + seam commits
- [x] Size-aware six-character staging with automated overlap tests
- [x] Speaker-matched captions in SRT and burned frames (technical)
- [x] Missing-asset and missing-TTS fail closed
- [x] Kids Letters + Magical Forest frozen
- [x] Fictional rehearsal copy / deny / rollback
- [x] A–G technical fixtures with decode + checksums
- [ ] Human A/V watch of B/C/E/F on a real display/speakers
- [ ] 90-second educational encode at full length
- [ ] 1800s six-chapter cinema encode
- [ ] Phoneme-accurate lip sync (no $0 engine)
- [ ] Authorized recorded singing / vocals
- [ ] Live AI Director (no $0 local model verified)
- [ ] Owner acceptance of Magical Forest / Kids Letters (blocked on purpose)
- [ ] Staging or public access

## 9. Remaining blockers

| Blocker | Why | What remains |
|---|---|---|
| 90s / 1800s customer-quality picture | Zero extra spend; long encodes are not claimed as cinema | Owner may later run uncapped local ffmpeg on this branch |
| Photoreal animation | Not in included stack | Keep puppet-keyframe label |
| Phoneme lip sync | No included phoneme aligner | Mouth RMS/windows only |
| Singing / licensed catalog | No authorized vocal model; reconstruction forbidden | Instrumental original scores only |
| Live AI assistant | Live model BLOCKED until a verified $0 local runtime exists | Templates remain labeled templates |
| Family productions | Guard holds; rehearsal is fictional JSON only | Separate owner-approved private import |
| Staging / public | Release STOP; no deploy | Independent review, then a later authorization |

## 10. Rollback

1. Leave `NOVA_CREATIVE_DIRECTOR_V2_ENABLED` unset/false.
2. Do not merge this branch into #755, staging, or main.
3. `git checkout cursor/creative-studio-v2-staging-review-a35a` restores PR #755 at `1822b1d9`.
4. Camera/seam-only review head is `6fac7b63` if this quality-pass commit must be dropped.
5. Delete `/tmp/amicor-director-v2-owner-acceptance-2026-12-31` and any `NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT` tree. No Creative media root is used.
6. Rehearsal rollback: `rehearsal_rollback` with the copy id, or delete `…/rehearsal-copies/<owner>/<id>/` only.

## 11. Next safe action

Independent owner review of this branch and the `/tmp` artifacts. **Do not** merge, deploy, enable paid generation, or test family productions until that review. If authorized next, run a watched 90s Harbor Tide Lesson encode locally with `NOVA_CREATIVE_DIRECTOR_ACCEPTANCE_SECONDS` unset, still on this review branch, still with Release STOP on.

## 12. Bugbot follow-up (review branch only)

PR #757 Bugbot on `da24a370` found five issues. Autofix was **not** used (spend limit). Fixes landed on this same authorized review branch with `[skip ci]`. No merge, deploy, or extra spend.

| Severity | Finding | Fix |
|---|---|---|
| High | `rehearsal_rollback` joined caller `rehearsal_id` and deleted without a folder bound or auth gate | `rehearsal_folder()` requires `rehearsal_[12 hex]` + owner id, resolves inside the owner rehearsal root, and rollback now requires the rehearsal authorization env |
| Low | Speaker names longer than 25 characters were reassigned | Caption parse accepts up to 80 characters and keeps an attributed `Name: line` even if it misses the regex; mouth matching uses the same parse |
| Medium | `_guess_category` mapped any `lesson` substring to `childrens_story` before commercial/movie | Removed the `lesson` needle; `educational cartoon` still maps to children's story |
| Low | Imported-still encode omitted `voice_kind` | All three encode branches now set `voice_kind` via `voice_kind_label` |
| Medium | Reserved title bar could be shorter than the painted wrap | Motion and imported-still frames measure wrap first, then place cast slots using that bar height |
| Medium | Measured bars could collapse the cast band and `safe_cast_slots` fell back to the full frame | `clamp_overlay_bars` keeps a 36px cast band; overlay paint uses the clamped heights |
| Medium | Instructional `Count with me:` / `Note:` prefixes were treated as speakers | Speaker parse requires a proper name (particles/accents allowed) or a known cast prefix |
| Medium | Story previews could burn `Pip Quill: pip quill:` | `format_spoken_caption` strips a duplicate prefix; story dialogue uses attributed lines; timed cues receive the cast |
| Medium | Names with particles/accents were reassigned | Parse keeps `Jean de la Roche` / `María José` as speakers |
| Medium | `End of the Lesson:` / `Next Step:` / `Please Note:` parsed as speakers | Any non-particle heading word rejects the prefix; `count` is not a heading, so `The Count` stays a speaker |
| Low | Empty `Name:` remainder was treated as no match and duplicated | Remainder returns `""` after a matched colon; format keeps `Name:` so mouth matching can recover the speaker |
| Medium | A caption that was only a cast name was rewritten to an empty `Name:` label | Bare names stay spoken dialogue; only `Name:` / `Name: line` are speaker labels |
| Low | `Time:10:30` / `HTTP://` parsed as speakers | Non-cast speakers require colon plus whitespace, and the name itself cannot contain a colon |
| Low | Casefold prefix slicing could corrupt `Straße` | Remainder walks original glyphs until the folded prefix equals the folded name |
| Medium | First `": "` dropped `Name : line` and could bind `Step:1: Count` | Split uses `^([^:]{1,80}?)\s*:\s+` so spaces around the colon are allowed and later colons stay in the line |
| Medium | `The Count` was rejected because `count` was a heading word | `count` is not a heading word; titled names stay attributed while `Next Step` / `Please Note` do not |
| High (latent) | Same-length surnames (`Lina Reed` / `Theo Reed`) matched by folded length | Remainder compares folded text, not character counts |

Regression tests: path-traversal rollback, unauthorized rollback, long speaker names, instructional colons, overlay clamp on short CTA frames, commercial+lesson category, voice_kind on imported still, heads vs painted title bar, `Name : line`, `The Count`, `Step:1: Count`, `Next Step` / `Please Note` / `A Lesson`, empty `Name:` remainder, Lina Reed vs Theo Reed.

## 13. Follow-up 2026-12-31 — category registration + rehearsal bound (this commit)

Parent `828afc6a338f248fd4b2fbe6e8eade9f785de9e9`. Review branch unchanged. `[skip ci]`. No merge, deploy, Autofix, or extra spend.

### Defects fixed

1. **`educational_cartoon` was not a Director category.** `FIXTURES` and `_render_educational_cartoon` existed, but `create_session(category="educational_cartoon")` raised `INVALID_CATEGORY`, so `run_acceptance_suite` never reached the six-cast fixture. Canonical id `educational_cartoon` is now in `DIRECTOR_CATEGORIES` (90s, B01). Alias `educational-cartoon` resolves to it. `_guess_category("educational cartoon …")` maps here. `childrens_story` (Pip / A03) is unchanged. `run_acceptance_suite` now creates real sessions for every fixture, including B01.
2. **`rehearsal_folder` accepted owner_id `.` / `..`.** Owner ids must start with alphanumeric and cannot contain path/dot-only segments. Resolved `owner_root` must be a strict child of the resolved rehearsal root; the copy folder must be a strict child of that owner root. Symlinked owner folders are refused. Lookup / verify require the manifest `owner_id`, `rehearsal_id`, and `source_session_id` to match. Rollback of a complete copy still requires that match; an incomplete bounded copy with no manifest (empty folder or locked original only) can be removed. Extra files, child symlinks, and owner-mismatched JSON are refused. Failed creates delete the incomplete folder. Magical Forest / Kids Letters remain fail-closed.

### Local $0 tests

```bash
export TESTING=true
export NOVA_CREATIVE_DIRECTOR_V2_ENABLED=true
python3 -m pytest -q \
  backend/tests/test_nova_director_safe_staging.py \
  backend/tests/test_nova_director_rehearsal.py \
  backend/tests/test_nova_director_seam_clock.py \
  backend/tests/test_nova_creative_director_v2.py \
  backend/tests/test_nova_creative_director_v2_http.py \
  backend/tests/test_nova_creative_director_v2_ui.py \
  backend/tests/test_nova_creative_director_v2_acceptance.py \
  backend/tests/test_nova_creative_director_v2_motion.py \
  backend/tests/test_nova_creative_director_v2_av_corrections.py \
  backend/tests/test_nova_creative_director_v2_library.py
```

**166 passed.** Includes `test_run_acceptance_suite_includes_educational_cartoon` (real `create_session`, not the private renderer) and rehearsal `.` / `..` / symlink / wrong-owner / rollback tests. Fictional tmp dirs only.

### Full-duration fictional exports (cap unset)

Isolated root `/tmp/amicor-director-v2-followup-2026-12-31`. Not cinema. Puppet keyframes + espeak-ng synthetic narration where present. Human A/V **NOT_RUN**. Live AI / singing / phoneme lip-sync **BLOCKED**.

| Cat | Result | Duration | Notes / checksum |
|---|---|---|---|
| A UI / lifecycle | **PASS** technical | — | HTTP/UI/lifecycle tests in the 166; Director V2 default OFF; Release STOP on |
| B educational 90s | **PASS** technical | 90.000s 960×540 h264+aac | `ee9447f16a530aec6bb5f2917142134ed89ae304d7eaa1cc6843907564dbc7f2`; six attributed SRT speakers; `synthetic_narration`; not singing |
| C movie 1800s | **PASS** technical | 1800.128s 960×540; 6×300s chapters | `88933de847b277a1e144db1daf9597768e5586bc2d0a7236ad55b49a93b9739c`; resume rebuilt last chapter, first chapter mtime unchanged; `full_length_customer_quality=false` |
| D soundtrack | **PASS** technical | WAV 150.000s + MP3 150.024s | Canonical fixture is 150s (not 20–60s). WAV `7d32a7fbf939bfe7926ff1827131b2324047fa0ba3ce861673ddef4b5c60c950` MP3 `fbed9ac010cd46d26ac80852c9bd6862fb453ca31a4cce50d595350e46218317` |
| E music video | **PASS** technical | 210.000s | Original score + puppet cuts; not licensed vocals |
| F commercials | **PASS** technical | 15.000 / 30.000 / 60.000s | Northwind Kettle; decode OK |
| G package ZIP | **PASS** technical | ZIP + images + social 45.000s | `00e3eec226245c4d88a568f80310f922e74ea15848917aa12cdf032d90b01fa4` |
| Image / social | **PASS** technical | social 45.000s 540×960 | Image stills + Harbor Lamp vertical |

Protected-title guards: Magical Forest Adventure **true**, AMICOR Kids Letters Come Alive **true**, Harbor Tide Lesson **not** protected. No family media in Git.

### Outstanding owner blockers

- Human audiovisual watch and owner cinematic acceptance remain **NOT_RUN**.
- 1800s join is a technical puppet assembly, not a 30-minute movie.
- Offline espeak-ng is synthetic narration, not singing or phoneme-accurate lip sync.
- Live AI stays **BLOCKED**.
- Next action: independent owner verification. Do not merge, deploy, or open family productions.

## 14. Follow-up 2026-12-31 — rehearsal source integrity + private quality review

Parent `50919d9a7e20ab41bb9a4e0d7cdffb51077792da`. Review branch `amicor/creative-studio-v2-camera-safety-review`. `[skip ci]`. No merge, deploy, Autofix, paid APIs, or 1800s rerender. Method: ffprobe, ffmpeg full decode, frame extracts, SRT/text, astats. **No human watch or listen.** Existing full-duration files were reused.

### 14.1 Rehearsal source-identity fix

Changing only `manifest.source_session_id` to another fictional id previously left `verify_rehearsal_checksums` at `ok=True` because checksums of `original-locked.json` and `rehearsal-session.json` were untouched, and `_copy_folder_source_id` overwrote source values instead of requiring equality.

Now lookup / verify / complete-copy rollback:
- refuse extras, child symlinks, and non-regular files in the bounded owner/copy directory **before** reading manifest or checksums
- require `original-locked.json` id, `rehearsal-session.json` `source_session_id`, and `manifest.source_session_id` nonempty and equal
- require matching `owner_id` on all three records and matching copy id on session + manifest
- raise on original or copy checksum mismatch
- incomplete copies with no manifest can still roll back (empty or original-locked only); mismatched sources or links still fail closed

Magical Forest / Kids Letters guards unchanged.

### 14.2 Existing artifact reuse (no rerender)

All listed files still exist under `/tmp/amicor-director-v2-followup-2026-12-31/exports/owner-a/`. Decode returncode 0. Peak level about −9 to −11 dBFS (WAV −8.98); not 0 dBFS clipping.

| Cat | Technical | Quality / owner | Path · duration · sha256 |
|---|---|---|---|
| A UI / lifecycle | **PASS** | **NOT_RUN** owner | 172 local tests; Director V2 default OFF; Release STOP on |
| B educational 90s | **PASS** | **PARTIAL** (frame/metric only) | `cdir_d1e34aaa8355/acceptance-0/B01-harbor-tide-lesson.mp4` · 90.000s 960×540 h264+aac · `ee9447f16a530aec6bb5f2917142134ed89ae304d7eaa1cc6843907564dbc7f2` · SRT six speakers Mira/Theo/Nia/Calder/Remy/Lina · burned captions match SRT · six-cast no overlap/crop in sampled frames · espeak `synthetic_narration`, not singing · mouth motion is RMS/sine, not phoneme sync |
| C movie 1800s | **PASS** technical | **FAIL quality correspondence on this encode; not cinema** | `cdir_7c7f8d48b91b/acceptance-0/movie/longform-joined.mp4` · format 1800.128s · video 1800.106s / audio 1800.128s · 6×300.000s chapters · `88933de847b277a1e144db1daf9597768e5586bc2d0a7236ad55b49a93b9739c` · **this file was not rerendered** · chapter SRT is title/heading only; burned captions are spoken lines · hard template cut at 300s · chapters 1–6 reuse the same two dialogue beats · `full_length_customer_quality=false` |
| D soundtrack | **PASS** | **PARTIAL** | WAV 150.000s pcm_s16le `7d32a7fbf939bfe7926ff1827131b2324047fa0ba3ce861673ddef4b5c60c950` · MP3 150.024s `fbed9ac010cd46d26ac80852c9bd6862fb453ca31a4cce50d595350e46218317` · original score; not vocals; no human listen |
| E music video | **PASS** | **PARTIAL** | `cdir_124fdd566ec6/acceptance-0/A04-copper-rail-trio.mp4` · 210.000s · `7266903ec5fc17ca3801e02f0aafb3d104a588cc08d838adb81987fd53930fde` · instrumental puppet cuts; caption is scene text, not lyrics · not singing |
| F commercials 15/30/60 | **PASS** | **PARTIAL** | A02 Northwind · 15.000 `8099fcc043feb9a935dce96cd84dc250d1b5266f37be2d814f6be052568d9aed` / 30.000 `6d7d96eb90203264858f3b2397b2b5962e10c87ab5f3dde9c42aa03c87d78ee8` / 60.000 `493852f3343b7841f898e83801eb2bd8f512823ea9c74e1709109643769316da` · SRT matches burned CTA at sampled 10s · Calder in frame · fictional brand |
| G ZIP + images + social | **PASS** | **PARTIAL** | ZIP `00e3eec226245c4d88a568f80310f922e74ea15848917aa12cdf032d90b01fa4` · 15 members · social A01 45.000s 540×960 `97cb8c4d257d0e8ce3d50520cbf3f2b1b7c92d42513799af1e619127f33a5309` · vertical title/shot line wraps on the 540px bar |
| Live AI / singing / phoneme lip-sync | **BLOCKED** | **BLOCKED** | no verified included capability at $0 |
| Human A/V watch | **NOT_RUN** | **NOT_RUN** | independent owner playback required |

Protected-title guards: Magical Forest Adventure **true**, AMICOR Kids Letters Come Alive **true**. No family media in Git.

### 14.3 Quality fix implemented (short preview only)

Longform now writes chapter SRT from the same attributed spoken cues used for burned captions and local speech (`chapter_spoken_cues`). Resume includes `caption_schema=spoken_attributed_v1` in `plan_key`, so a verified chapter with title-only SRT is rebuilt instead of reused. The existing 1800.128s file still has the old title-only SRT; it was not rebuilt. An 8-second two-chapter fictional preview in tests proves SRT contains `Wren Solace:` / `Bram Kite:` dialogue rather than title-only cues.

### 14.4 Owner playback checklist (actual 90s pilot and 30-minute fixture)

Do not treat this as cinematic acceptance. Play the files at the paths above (or recopy them from this VM before `/tmp` is cleared).

**Harbor Tide Lesson (90s)**
1. Confirm 90.000s A/V and six SRT speakers in order.
2. Watch whether each speaker’s mouth is the one named on the caption; expect approximate motion only.
3. Confirm six puppets stay in-frame without overlap.
4. Listen for espeak intelligibility; this is synthetic narration, not a child-facing performance.

**Lantern Cartographers join (1800.128s)**
1. Confirm 6×300s chapter files still decode and the join is 1800.128s.
2. At 299.5s / 300.5s note the hard palette cut (chapter seam), not a cinematic transition.
3. This encode’s SRT does **not** match burned dialogue; after this commit, new encodes should. Do not assume the 30-minute file picked up the SRT fix.
4. Chapters repeat the same two spoken beats. This is a technical assembly, not a 30-minute story.
5. Owner cinematic pass remains **NOT_RUN**.

**Retrieval (no extra spend, no public links)**
- Exact files: `/tmp/amicor-director-v2-followup-2026-12-31/exports/owner-a/…` on the review VM (ephemeral).
- Metric JSON: `/tmp/amicor-director-v2-followup-2026-12-31/private-quality-review.json`
- Representative frames attached on PR #757 from `/opt/cursor/artifacts/director-v2-private-review/` (PNGs only; no MP4s in Git).
- To rebuild later locally: `TESTING=true NOVA_CREATIVE_DIRECTOR_V2_ENABLED=true` with `NOVA_CREATIVE_DIRECTOR_ACCEPTANCE_SECONDS` unset, isolated root, fictional fixtures only.

### 14.5 Outstanding blockers

- Human audiovisual watch and owner cinematic acceptance **NOT_RUN**.
- 1800s join is a technical puppet assembly; repeating chapter dialogue; old SRT on that file.
- Offline espeak-ng is not singing and not phoneme-accurate lip sync.
- Live AI stays **BLOCKED**. Options without spending: keep blocked; or a later owner-approved included-capability pass if one is verified in-tree. Do not buy generators.
- Next action: independent verification of this integrity fix and review evidence. Do not merge, deploy, or open family productions.

## 15. Follow-up 2026-12-31 — production-quality implementation pass (not another smoke report)

Parent `71ead7c1f25b052a2e04dee3fc045ed5b9983b85`. Review branch `amicor/creative-studio-v2-camera-safety-review`. `[skip ci]`. No merge, deploy, Autofix, paid APIs, metered CI, 1800s rerender, or Magical Forest / Kids Letters access.

This pass implements controls on the existing local encode/editor path. It is **not** professional cinema. TTS, RMS mouth motion, templates, and a valid MP4 are **not** owner cinematic acceptance.

### 15.1 What genuinely improved

1. **Character performance.** Grounded walk plants one foot at cycle extrema. Idle no longer slides both heels. Talk/listen/react/gesture change arms, gaze, blink, and mouth. Close/reaction shots show a subset instead of six identical looping puppets.
2. **Story and dialogue.** Scene/shot plans carry goal/conflict/discovery/resolution, shot kind, environment, mix cue, and speaker. Spoken captions, SRT, and local speech share one timeline with silent reaction pauses. Chapter 2+ dialogue now varies; chapter 1 keeps the existing Wren/Bram lantern-map beats.
3. **Music / singing honesty.** Ducking already existed. Owner vocal stems remain the `narration` import. New `word_timing` JSON import drives viseme windows when provided. Live singing, live alignment, and true lip sync stay **BLOCKED**. espeak voices are TTS variants (`en-us+f3`, `en-gb`, `en-gb-scotland`, `en-029`, `en-gb-x-rp`), not singing.
4. **Cinematic presentation.** Per-shot environments (harbor day/dusk, dock night, fog, workshop, shore), eased camera, wide/medium/close/reaction composition, and soundtrack/dialogue mix cues travel with the encode.
5. **In-app Director.** Guided workflow captures intent, builds an editable shot/scene/cue plan, validates missing rights/assets, revises by scene, and labels live AI **BLOCKED**. Deterministic templates are not live AI. Shot list is visible in the Director panel.

### 15.2 Private 75s six-cast sequence (new encode only)

Local ffmpeg + espeak-ng. `$0`. Fictional Harbor Tide Lesson cast. Not the old 90s B01 file and not the 1800s join.

| Item | Value |
|---|---|
| Path | `/tmp/amicor-director-v2-quality-2026-12-31/Q01-harbor-tide-six.mp4` |
| Duration | **75.000s** (600 frames @ 8 fps, 960×540 h264 + aac 48 kHz) |
| Size | 4,140,033 bytes |
| sha256 | `8c9f506e53f4836e97545f7241ad49b50d1c34d59fd7997b03d0cb129be19c49` |
| Render | `illustrated_puppet_keyframes` |
| Audio | `ducked_score_plus_speech` / `synthetic_narration` |
| Mouth | `rms_energy` (not phonemes) |
| lip_sync / phoneme_accurate / true_lip_sync | **false** |
| singing | **BLOCKED** |
| SRT | `/tmp/amicor-director-v2-quality-2026-12-31/Q01-harbor-tide-six.srt` — 10 spoken lines + 9 silent reaction holds |
| Timeline JSON | `/tmp/amicor-director-v2-quality-2026-12-31/Q01-harbor-tide-six.json` |
| Frames | `/opt/cursor/artifacts/director-v2-quality-pass/` |

Shot / cue clock (spoken windows; 0.7s silent holds between lines):

| Shot | t | Kind | Env | Beat | Speaker / line |
|---|---|---|---|---|---|
| 1 | 0.0–6.8 | wide | harbor_day | goal | Mira Quill: Tonight we keep the channel marks in order. |
| 2 | 7.5–14.3 | medium | harbor_dusk | conflict | Theo Reed: I see the first buoy, but the fog is moving. |
| 3 | 15.0–21.8 | close | dock_night | discovery | Mira Quill: Hold. Count with me before we step closer. |
| 4 | 22.5–29.3 | wide | channel_fog | resolution | Nia Lamp: Three sits by the quiet dock — I did not expect that gap. |
| 5 | 30.0–36.8 | medium | workshop | goal | Calder Finch: Then we are not looping the same sentence. We are checking the path. |
| 6 | 37.5–44.3 | medium | shore | conflict | Remy Cole: I have the last red mark. Say when the lesson is done. |
| 7 | 45.0–51.8 | close | harbor_day | discovery | Lina Reed: Six, and we stop. No extra verse. |
| 8 | 52.5–59.3 | medium | harbor_dusk | resolution | Theo Reed: The fog thins. The workshop lamp is still lit. |
| 9 | 60.0–66.8 | medium | dock_night | goal | Nia Lamp: Shore birds wait. We do not add another chorus. |
| 10 | 67.5–75.0 | wide | channel_fog | conflict | Mira Quill: Goal, conflict, discovery, resolution. The path is closed. |

Sampled frames (automatic, unique=6, not black): `q01-t1p5-wide-goal.png`, `q01-t12-medium-conflict.png`, `q01-t28-wide-resolution.png`, `q01-t45-close-discovery.png`, `q01-t62-medium-goal.png`, `q01-t73-wide-conflict.png`.

**Functional:** decode 75.000s, 10 shot kinds/environments, six named speakers, ducked original score, SRT matches spoken timeline. **Artistic / audible quality:** **NOT_RUN** (no human watch or listen). Geometric puppets, espeak, 8 fps. Do not treat as production cinema.

### 15.3 Targeted tests (no seven-suite rerun)

`test_nova_director_performance.py` (8) plus motion, safe staging, rehearsal, UI, shorten-scene intent, chapter-1 cue contract, HTTP disabled status: **46 passed**.

### 15.4 BLOCKED / remaining quality gap

| Capability | Status |
|---|---|
| Live AI planning / NL director intelligence | **BLOCKED** — no verified $0 included model |
| Singing / vocal performance | **BLOCKED** — no authorized zero-cost singer |
| True lip sync / live phoneme aligner | **BLOCKED** — owner `word_timing` JSON only |
| Human A/V + owner cinematic acceptance | **NOT_RUN** |
| 1800s join | not rerendered; still a technical assembly |
| Prop vs body overlap on close shots | remaining (lantern/buoy can cover a puppet) |
| 8 fps geometric puppets | still not photoreal motion |

Next remaining gap after this pass: human playback of `Q01-harbor-tide-six.mp4` plus a later pass on prop/framing collisions and true performance if an owner-authorized $0 vocal/aligner ever exists. Do not merge, deploy, spend, or open family productions.

## 16. Bugbot follow-up on `20c2a9fc` (no Autofix, no re-encode)

PR #757 Bugbot filed 10 encode-path issues on the quality-pass commit. Autofix was **not** used (spend limit). Fixes land on `amicor/creative-studio-v2-camera-safety-review` with `[skip ci]`. The private 75s `Q01-harbor-tide-six.mp4` was **not** rerendered. Magical Forest / Kids Letters untouched. Spend **$0**.

| Bugbot | Fix |
|---|---|
| Silent holds dropped; `shot_at` jumped to last shot | `build_shot_plan` keeps empty-caption reaction shots; `shot_at` uses last start≤t |
| Short cues inverted after pause | Never invert; skip hold when remaining spoken span is too small; idempotent if holds exist |
| Preview ignored edited shot plan | `_plan_preview_kwargs` / `_merge_talking_plan` pass stored shots, scene dialogue, and `reaction_pauses` into `assemble_talking_clip`; kinds overlay the rebuilt caption clock |
| Storyboard kept stale approvals | `generate_storyboard` bumps `plan_version` and invalidates approvals |
| Scene `reaction_pause` unused | `scene_pause_map` feeds `insert_reaction_pauses(..., after=)` |
| Imported stills dropped `word_timing` | Still-motion encoder uses owner viseme windows; still **not** true lip sync |
| Close scale ×1.22 broke safe slots | Extra close scale removed; slot scale stays as fitted |
| 1-cast storyboard IndexError | `production_scenes` count = `max(1, min(6, len(lines)))` |
| Sidecar SRT written before pauses | SRT written from `encoded["timed_cues"]` after assemble (educational, story, social, commercial, longform) |
| `capture_intent` rewound next_action | Only advances from empty/choose/update_plan; chat intent uses `_bump_plan(reroute=False)` |

Targeted tests in `test_nova_director_performance.py`: **13 passed**. No seven-suite rerun. No 1800s rerender. Human A/V and owner cinematic acceptance remain **NOT_RUN**. Live AI / singing / true lip sync remain **BLOCKED**.

Bugbot on `82ec843c` found four follow-on mismatches. Fixed without Autofix: scene kind edits and overlay now key on `scene_index` + spoken/hold identity (not raw shot index); a requested pause after the last scene is inserted; preview speaks `dialogue` or `description` like the storyboard. Tests: **15 passed**.

Bugbot on `76b875ab`: `_empty_plan` placeholder descriptions (`Original planned beat N for …`) are no longer treated as spoken lines, so storyboard still fills attributed dialogue. Real description-only scenes remain spoken. Tests: **16 passed**.

Bugbot on `d0ea064b`: first storyboard hydrates placeholder beats **in place** (`hydrate_placeholder_scenes`) so pre-storyboard pauses/camera/durations and partial revises survive, and 3-scene categories stay 3 scenes. Tests: **17 passed**.

Bugbot on `4b9c0b8e`: short/empty casts now get enough unique original lines to fill every placeholder scene (`enough_story_lines`). Tests: **18 passed**.
