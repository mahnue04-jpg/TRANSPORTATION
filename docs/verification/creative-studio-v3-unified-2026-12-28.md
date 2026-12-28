# Creative Studio V3 unified production engine — 2026-12-28

## Candidate

- Branch: `cursor/creative-studio-v3-unified-dbe7`
- Base: staging `amicor/creative-audio-offline-refinement` at `eeccf61812dbb29462ac4ac23b8e4308188cf7b0`
- Import source reconciled: PR #750 commit `150ad9894b21f344360fbb1abe2e240699898466`
- PR #750 is not merged.
- Existing staging deployment is not overwritten.

## Rollback

Redeploy staging from `amicor/creative-audio-offline-refinement` at `eeccf61812dbb29462ac4ac23b8e4308188cf7b0`.
That commit is the rollback point for the seven-workspace dashboard and the six-character preset engine.
This candidate stays undeployed until separately authorized.

## Release

`RELEASE_STOP_ACTIVE` stays true. Movie Studio produce returns HTTP 409 `RELEASE_STOP` and starts no production render.
Owner validation encoding writes a local MP4 and does not lift Release STOP.
No paid providers, credential changes, production deployment, or automated monitoring.

## What the unified candidate does

- Keeps the seven Creative Studio workspaces and the existing cartoon, drama, commercial, music, image, media, and production controls.
- Adds Movie Studio import, Character Library, scene assignment, and project persistence inside the Movie Studio workspace.
- Removes the imported-character two-character and six-character caps. Progressive scene sizes are 12, 25, 50, 100, and 500, and larger casts are accepted when available memory allows, up to an architectural ceiling of 2000.
- Connects animated-movie and music-video jobs to the imported-character engine when the project already has imported Character Library artwork and assigned scenes.
- Adds an Imported Character Library cast choice for talking-cartoon jobs.
- Lets short-drama plans save two or more characters.
- Adds an owner-only validation encode with scene sequencing, fade transitions, camera motion, local audio mix, playback, and MP4 export.
- Binds imported identities, image files, relative height, clothing notes, roles, rigs, environments, dialogue, sound effects, and soundtracks into a renderer plan.
- Draws imported images in `movie_render.py`. Preset cartoon characters are refused on that path.

## Focused verification

- `backend/tests/test_nova_creative_movie_studio.py` and `backend/tests/test_nova_creative_v3_unified.py`: passed, including owner validation encode and imported movie-job binding
- `backend/tests/test_nova_short_drama.py`: 13 passed
- `node --test static/nova-creative/movie-studio-role.test.cjs`: 5 passed
- Short-drama plan edits keep Movie Studio storyboard scenes on separate indexes. Incomplete JSON extra-character lines block the save with a visible error instead of being split on `|`.
- `node --test static/nova-creative/creative-drama-extra.test.cjs` covers that extra-character parser.
- Local signed-in check: after a storyboard import and drama plan edit, progress stayed `0/6 motion shots · 0/6 dialogue voices`, and drama shots stayed indexes 1-6 with the imported scene at index 7.
- When a project already has its own storyboard, Movie Studio import scenes stay out of video generation and final promo assembly. A pending motion task for an imported scene is not resumed onto the storyboard. A project whose only scenes are imports can still use those imported scenes.
- Local signed-in check encoded a 2-second owner validation MP4, played it in Movie Studio, and kept produce at HTTP 409 `RELEASE_STOP`
- The validation MP4 is H.264 960x540 at 12 fps with AAC audio. Encode time for that 24-frame clip was 2.23 seconds.
- Single-frame compositing succeeded again at 12 characters in 0.101 s and 600 characters in 0.684 s. Peak process RSS was about 128 MB. These stills are not Mahyen, Issa, or Yeawon.

## Narration image

The Render staging service is a Python service and does not build `backend/Dockerfile`.
The narration smoke workflow previously built that Dockerfile with context `./backend`, while the Dockerfile copies repository-root paths. The workflow now builds from the repository root with `-f backend/Dockerfile`.
Docker was not available in this environment, so the image build itself was not re-run here.

## Limits

- Full Movie Studio production stays closed while Release STOP is active.
- Owner validation encoding is capped at 24 seconds and 960x540.
- Preset talking-cartoon designs remain the original preset cast. Casts larger than that preset set must use imported Character Library artwork.
- Drama motion and voice generation still use configured providers and stay off unless those providers are separately authorized.
- Facial animation and lip sync require rig face regions. They are viseme overlays, not photoreal lip sync.
- Articulated part motion requires rig part images. A still image alone receives whole-sprite motion only.
- Mahyen, Issa, and Yeawon production files were not in this repository. Those names stay missing until the owner imports the actual files.
- The Crystal walking commercial path is unchanged.
