# Creative Studio V3 unified production engine — 2026-12-28

## Candidate

- Branch: `cursor/creative-studio-v3-unified-dbe7`
- Base: staging `amicor/creative-audio-offline-refinement` at `eeccf61812dbb29462ac4ac23b8e4308188cf7b0`
- Import source reconciled: PR #750 commit `150ad9894b21f344360fbb1abe2e240699898466`
- PR #750 is not merged.
- Staging (`nova-studio-validation-350`) already runs an earlier commit of this branch. See Staging candidate.

## Rollback

Redeploy staging from `amicor/creative-audio-offline-refinement` at `eeccf61812dbb29462ac4ac23b8e4308188cf7b0`.
That commit is the full rollback point for the seven-workspace dashboard and the six-character preset engine. It predates Movie Studio, so imported projects are not usable there, and it lacks the block on public URLs for older imported media.
To undo only the newest candidate, redeploy the commit Render lists as live before that deployment.
The newest candidate stays undeployed until separately authorized.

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

## Production readiness

- Restored the Creative Studio disclaimer that names the local branded image-animation fallback. The existing acceptance test was left unchanged.
- Talking-cartoon jobs with `cast_source` imported, music-video jobs with an imported cast and storyboard, and short-drama owner validation encodes use the imported-character engine. African movie is a Movie Studio production kind on that same engine. Commercial validation uses the same owner encode.
- A saved cartoon draft restores the Imported Character Library cast choice.
- Short drama has an imported-character validation encode control. Paid drama motion and voice generation stay off unless separately authorized.
- Continuous validation encode covered two interacting fixture characters, an imported voice, a rig part, fade transitions, and an audible AAC track. Fixture names were used because Mahyen, Issa, and Yeawon artwork is not in this repository.
- Progressive group encodes of 12, 25, 50, and 100 imported characters stayed within the local resource budget. Six-frame 320x180 encodes took 0.503 s, 0.586 s, 0.903 s, and 1.027 s. Peak process RSS stayed about 111 MB.
- Signed-in Creative Studio check created a project, imported a storyboard and script, registered fixture characters, saved, reopened, encoded a 2-second 960x540 H.264/AAC validation MP4, played it, and kept produce at Release STOP.

## Import Mahyen, Issa, and Yeawon

The actual artwork, voices, rigs, scripts, and storyboards are not in this repository. Import them in Creative Studio. Do not rename fixture images to those names.

1. Sign in and open Creative Studio → Movie Studio at `/nova/creative#movie-studio`.
2. Create or select the project.
3. Import the storyboard, then import the script.
4. For Mahyen, then Issa, then Yeawon: enter the exact name, choose the role, choose the reference image, check the authorization box, and click Import character image. The image must be PNG, JPG, JPEG, or WEBP and at least 64 by 64 pixels.
5. Import each character voice. The voice character name must match the Character Library name. Authorize the file. WAV, MP3, and M4A are accepted.
6. Import each character rigging JSON and any movement JSON.
7. Assign the imported characters, speakers, environments, movements, voices, sound effects, and soundtracks to each scene.
8. Save scene and dialogue assignments, then save the Movie Studio project.
9. Encode the owner validation MP4 and play it in Movie Studio. Check production controls to confirm Release STOP is still active.

A missing file stays missing. Creative Studio does not create a stand-in for Mahyen, Issa, or Yeawon.

## Staging candidate

This branch is the staging candidate for the existing paid Render staging service.
On December 28 the staging page files matched `c9eb94db`, `76fb89d2`, and `8f130711`, whose compared page files are identical. Read the exact live commit from the Render dashboard. The Character Library management commits are not deployed.
After owners authorize deployment, deploy this branch only to that existing staging service.
For rollback, see the Rollback section.

## Limits

- Full Movie Studio production stays closed while Release STOP is active.
- Owner validation encoding is capped at 24 seconds and 960x540.
- Preset talking-cartoon designs remain the original preset cast. Casts larger than that preset set must use imported Character Library artwork.
- Drama motion and voice generation still use configured providers and stay off unless those providers are separately authorized.
- Facial animation and lip sync require rig face regions. They are viseme overlays, not photoreal lip sync.
- Articulated part motion requires rig part images. A still image alone receives whole-sprite motion only.
- Mahyen, Issa, and Yeawon production files were not in this repository. Those names stay missing until the owner imports the actual files.
- The Crystal walking commercial path is unchanged.

## Independent correction and owner-artwork component acceptance (December 28)

The correction preserves Release STOP and the existing production prohibition. Validation exports are immutable and bounded to 24 seconds; missing, silent, mismatched or truncating dialogue fails closed. Waveform-derived mouth activity is approximate, not phoneme alignment. A speaker must remain visible for the assigned utterance; multiple voices need separate timed scenes. The renderer resolves assigned foregrounds, preserves the original image with incomplete rig assets, and applies character-specific translation and gestures without substituting preset artwork. The diagnostic workflow includes the dedicated Movie Studio, unified, short-drama and focused regression tests plus JavaScript role/drama tests.

Local focused validation: eight Python regression tests and ten JavaScript role/drama tests passed. The full service/database test suite requires the repository runner and was not executed locally.

With the actual owner-supplied Mahyen, Issa and Yeawon character sheet crops kept outside Git, the actual local Creative Studio import parser, scene assignment, render plan and encoder produced a 24-second visual-only MP4: 960x540, 12 fps, 288 frames, three scenes (The Adventure Begins, The Enchanted River, Finding the Star). Local decode succeeded. An assigned dialogue without recording was rejected. This is component-level evidence, not hosted UI or database acceptance. The preview is silent, uses existing local forest scenery, and shows whole-character movement, not natural articulated animation. No approved utterance recordings or complete rig assets were available. The actual artwork and privately saved MP4 are not committed. Full dialogue, articulated movement and signed-in playback acceptance remain open. Do not merge, deploy or incur paid provider charges.

## Character Library management (December 28 evening)

Character cards can edit name, role, clothing, and profile; replace a reference image while keeping assignments, rigging, and voice; preview and download the private reference image; and remove a character only after confirmation and a scene-usage check. Removal is recoverable and stays on the same project. It leaves the scene speaker and voice open instead of handing them to another character, and restore keeps assignments changed after the removal. Characters are matched by library id, so lines reassigned to someone else are not touched. Other owners cannot edit or download those files.

The live staging project Magical Forest Adventure — owner acceptance was not modified. This candidate is not deployed, staging does not yet expose the new Character Library routes, and the approved character sheets, storyboard, script, voices, rigs, forest environments, and authorized soundtrack were not available in this environment. Color-square fixtures were not imported as Mahyen, Issa, or Yeawon. Privacy fixture was removed only in a local automated project that also held those three names as test labels. Release STOP stayed active.
