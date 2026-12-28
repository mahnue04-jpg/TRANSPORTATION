# Creative Studio Movie Studio production integration

**Date:** 2026-12-28  
**Release STOP:** active  
**Production deployment:** not performed  
**Spending:** none

## Interface location

Signed-in Creative Studio page:

- App path: `/nova/creative#movie-studio`
- Static page: `/static/nova-creative/index.html#movie-studio`
- Section title: **Movie Studio**

An active project must be selected. Existing Creative Studio sections remain on the same page.

## Supported import formats

| Import | Formats | Limits |
|---|---|---|
| Storyboard | `.json`, `.csv`, `.txt`, `.md` | 1 MB, 40 scenes |
| Script | `.txt`, `.json`, `.md`, `.fountain` | 1 MB |
| Character reference image | `.png`, `.jpg`, `.jpeg`, `.webp` | 15 MB, 64×64 minimum, name and authorization required |
| Environment image | `.png`, `.jpg`, `.jpeg`, `.webp` | 15 MB, name and authorization required |
| Voice | `.wav`, `.mp3`, `.m4a` | 12 MB, Character Library name and authorization required |
| Soundtrack | `.wav`, `.mp3`, `.m4a` | 12 MB, name and authorization required |
| Rigging | `.json` | 1 MB, existing Character Library name required |
| Movement | `.json` | 1 MB |

## Behavior

- Storyboard import writes project scenes and a storyboard asset. It does not generate artwork or render a movie.
- Character reference images are registered in the Character Library. Missing names stay missing. No substitute character is created.
- Script import stores dialogue and assigns lines only when the speaker matches a Character Library name.
- Each imported scene can be assigned a character, environment, movement, voice, and soundtrack from imported assets.
- Save and reopen restore the Movie Studio package from project metadata and durable assets.
- Missing artwork, rigging, voices, environments, movements, soundtracks, storyboard, script, and dialogue assignments are listed.
- `POST /api/nova/creative/projects/{id}/movie-studio/produce` fails closed with Release STOP. No stand-in movie is rendered.

## Verification

- Focused tests: `backend/tests/test_nova_creative_movie_studio.py` — 6 passed.
- Local signed-in UI: storyboard, character image, script, environment, voice, soundtrack, movement, and rigging imported; assignments saved and restored after reload.
- Character Library preview restored after reload.
- Missing Jon artwork, rigging, and voice stayed listed. No substitute character was created.
- Production check returned HTTP 409 with Release STOP. No movie was rendered.
- Existing Creative Studio sections, including talking cartoon controls, remained on the page.

## Owner review

Final implementation report is for Saye and Sherita. Public release stays closed.
