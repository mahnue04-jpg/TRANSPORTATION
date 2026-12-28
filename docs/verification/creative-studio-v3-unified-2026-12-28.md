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

`RELEASE_STOP_ACTIVE` stays true. Movie Studio produce returns HTTP 409 `RELEASE_STOP` and starts no render.
No paid providers, credential changes, production deployment, or automated monitoring.

## What the unified candidate does

- Keeps the seven Creative Studio workspaces and the existing cartoon, drama, commercial, music, image, media, and production controls.
- Adds Movie Studio import, Character Library, scene assignment, and project persistence inside the Movie Studio workspace.
- Raises Movie Studio job capacity from two characters to six.
- Binds imported Character Library identities, image files, relative height, rigs, environments, dialogue, sound effects, and soundtracks into a renderer plan.
- Draws imported images in `movie_render.py`. Preset cartoon characters are refused on that path.
- Applies independent motion, rig-driven articulation when part images exist, facial blink and viseme overlays when face regions exist, camera crop, layered environment art, and local soundtrack plus sound-effect mixing.

## Focused verification

- `backend/tests/test_nova_creative_movie_studio.py` and `backend/tests/test_nova_creative_v3_unified.py`: 19 passed
- `node --test static/nova-creative/creative-jobs.test.cjs`: 13 passed
- Local signed-in Movie Studio check kept the seven workspaces, bound no preset characters, and returned HTTP 409 `RELEASE_STOP` with `render_started` false

## Limits

- Full Movie Studio movie encoding stays closed while Release STOP is active.
- The existing talking-cartoon job still draws preset characters. It does not consume Character Library images.
- Facial animation and lip sync require rig face regions. They are viseme overlays, not photoreal lip sync.
- Articulated part motion requires rig part images. A still image alone receives whole-sprite motion only.
- Mahyen, Issa, and Yeawon production files were not in this repository. Those names stay missing until the owner imports the actual files.
