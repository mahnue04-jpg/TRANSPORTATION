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
- Removes the Movie Studio two-character and six-character assignment caps. The imported-character renderer accepts progressive scene sizes of 12, 25, 50, 100, and 500, and larger casts when available memory allows, up to an architectural ceiling of 2000.
- Supports main, supporting, background, dancer, performer, and crowd roles, plus production kinds for African movies, animated cartoons, children's movies, music videos, commercials, television series, and full-length movies.
- Binds imported Character Library identities, image files, relative height, clothing notes, roles, rigs, environments, dialogue, sound effects, and soundtracks into a renderer plan.
- Draws imported images in `movie_render.py`. Preset cartoon characters are refused on that path.
- Applies independent motion, rig-driven articulation when part images exist, facial blink and viseme overlays when face regions exist, role-based placement, simple spacing, shared dance timing when a movement or music-video request asks for it, camera crop, layered environment art, and local soundtrack plus sound-effect mixing.
- Previewing one imported frame stays inside Creative Studio and does not encode a movie.

## Focused verification

- `backend/tests/test_nova_creative_movie_studio.py` and `backend/tests/test_nova_creative_v3_unified.py`: 33 passed
- `node --test static/nova-creative/creative-jobs.test.cjs`: 13 passed
- Local signed-in Movie Studio check kept the seven workspaces, previewed a 12-character imported frame, bound no preset characters, and returned HTTP 409 `RELEASE_STOP` with `render_started` false

## Scalable imported-character frames

Single 1280×720 frames were composited from local test stills. These stills are not Mahyen, Issa, or Yeawon, and no movie was encoded. Each row was measured in a fresh process. Available memory was about 3.8 GB.

| Characters | Result | Frame time | Process max RSS | Detail |
|---|---|---|---|---|
| 12 | rendered | 0.143 s | 115.0 MB | full |
| 25 | rendered | 0.092 s | 114.6 MB | medium |
| 50 | rendered | 0.123 s | 116.1 MB | medium |
| 100 | rendered | 0.181 s | 115.2 MB | crowd |
| 500 | rendered | 0.546 s | 118.3 MB | crowd |
| 600 | rendered | 0.681 s | 119.3 MB | crowd |

Verified simultaneous frame capacity on this machine is 600 imported stills. The renderer also accepted the 500-character tier. This is frame compositing only. It is not a verified full-movie, lip-sync, or crowd-performance capacity.

## Limits

- Full Movie Studio movie encoding stays closed while Release STOP is active.
- The existing talking-cartoon job still draws preset characters and remains capped at six. It does not consume Character Library images.
- The existing short-drama path remains two-character internal testing.
- Facial animation and lip sync require rig face regions. They are viseme overlays, not photoreal lip sync.
- Articulated part motion requires rig part images. A still image alone receives whole-sprite motion only.
- Eye contact is a facing adjustment toward the speaker, not gaze tracking.
- Collision avoidance is simple spacing, not physical simulation.
- Synchronized dance uses a shared beat phase when choreography is requested. It is not learned choreography.
- African movies, cartoons, children's movies, music videos, commercials, series, and full-length movies are supported as Movie Studio production kinds and imported-asset scenes. Finished genre productions were not rendered.
- Clothing and appearance are preserved from the imported artwork and stored notes. The renderer does not redesign costumes.
- Mahyen, Issa, and Yeawon production files were not in this repository. Those names stay missing until the owner imports the actual files.
- Frame benchmarks do not measure full-movie encode time.
- Crowd frames at 500 and 600 characters place many small imported stills. They are not a finished crowd performance.
