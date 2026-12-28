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

- Focused tests: `backend/tests/test_nova_creative_movie_studio.py` — 13 passed.
- Local signed-in review: a storyboard named Mahyen, Issa, and Yeawon on one scene. The Character Library stayed empty. Missing artwork, rigging, and voice stayed listed. Production check returned HTTP 409 with Release STOP. No substitute character and no movie were rendered.
- Local signed-in UI: storyboard, character image, script, environment, voice, soundtrack, movement, and rigging imported; assignments saved and restored after reload.
- Character Library preview restored after reload.
- Missing Jon artwork, rigging, and voice stayed listed. No substitute character was created.
- Production check returned HTTP 409 with Release STOP. No movie was rendered.
- Existing Creative Studio sections, including talking cartoon controls, remained on the page.

## Production cast and same-scene interaction

Movie Studio lists Mahyen, Issa, and Yeawon as the required production cast. Those names stay missing until the owner imports each actual reference image. No substitute artwork is created.

A scene can assign more than one imported Character Library entry, a speaker, and an interaction note, and that assignment survives save and reopen. This confirms the import workflow can hold multiple characters in one scene. It does not render them.

The actual Mahyen, Issa, and Yeawon production files were not found in the repository, Google Drive, or Dropbox during this review. Import remains blocked on those owner-held files.

## Animation engine compatibility

The existing staging service runs branch `amicor/creative-audio-offline-refinement` (`eeccf618`). Its layered 2D engine can place one to six characters in the same scene, with one speaker acting and the others listening.

This pull request is based on `main`. On this branch, a studio job still starts with at most two characters. Neither engine draws imported Character Library reference images. Movie Studio therefore records a non-rendering handoff and marks the engines incompatible with imported Mahyen, Issa, and Yeawon artwork until an owner-authorized mapping exists. Forest-friend presets are not used as substitutes.

## Render staging owner acceptance

Existing staging service: `https://nova-studio-validation-350.onrender.com/nova/creative`

Read-only check on 2026-12-28: the staging page is up. It already shows a Movie Studio workspace for cartoons and multi-character movies, including four-character and six-character forest friends. It does not include this branch's storyboard, script, or Character Library import panel.

This branch must not be deployed onto that staging service as-is. The staging page is a different Movie Studio workspace, and this branch does not contain the staging multi-character engine. A later authorized staging deploy needs a reconciled build that keeps the existing staging Movie Studio and adds the import panel. No deploy was performed.

Owner acceptance preparation, without deployment:

1. Keep Release STOP active.
2. Do not deploy this branch, and do not change staging credentials, until separately authorized.
3. Supply the actual Mahyen, Issa, and Yeawon reference images, voices, and rigs. Do not substitute other characters.
4. After a reconciled staging build is authorized, sign in and open the Movie Studio import panel.
5. Import only those owner-held files, assign all three to one scene with a speaker and an interaction note, and confirm the missing-asset list clears only for imported files.
6. Leave production controls closed. Do not render a stand-in movie.

## Owner review

Final implementation report is for Saye and Sherita. Public release stays closed.
