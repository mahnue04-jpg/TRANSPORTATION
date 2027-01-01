"""Isolated original acceptance fixtures for registered Director production categories.

Fictional brands and stories only. Never Magical Forest Adventure. Local
PIL + ffmpeg + original scores. Paid providers stay unused.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.director import plan_duration_cap
from app.core.nova.creative_studio.director_longform import render_or_resume_longform
from app.core.nova.creative_studio.director_media import (
    _ffmpeg,
    burn_caption,
    draw_original_scene,
    probe_media,
    wav_peak_ratio,
    write_score_wav,
    write_srt,
    write_zip,
)
from app.core.nova.creative_studio.director_motion import (
    MOTION_VISIBLE_CAST,
    assemble_talking_clip,
    motion_probe_frames,
    parse_spoken_caption,
)
from app.core.nova.creative_studio.director_protect import assert_fixture_is_original, assert_not_protected

# Entirely original fictional identities. Do not reuse owner-project names.
FIXTURES: dict[str, dict[str, Any]] = {
    "social_media_video": {
        "brand": "Harbor Lamp Co",
        "title": "Harbor Lamp Co — evening glow",
        "cta": "Visit harborlamp.example — fictional brand, not a live offer",
        "seconds": 45,
        "width": 540,
        "height": 960,
        "file_stem": "A01-harbor-lamp-social",
        "captions": [
            "Harbor Lamp Co lights the evening walk.",
            "Original brass, original glow, original story.",
            "Visit harborlamp.example — fictional brand.",
        ],
        "characters": [{"name": "Lina Reed", "color": (196, 132, 72)}],
        "palette": ((24, 48, 72), (196, 140, 64)),
    },
    "business_commercial": {
        "brand": "Northwind Kettle",
        "title": "Northwind Kettle — steady heat",
        "cta": "Northwind Kettle · fictional kitchen brand",
        "file_stem": "A02-northwind-kettle",
        "seconds_variants": (15, 30, 60),
        "width": 960,
        "height": 540,
        "captions": [
            "Northwind Kettle keeps the morning calm.",
            "Calder waits on the boil, then pours.",
            "Steam at the spout, kettle in frame.",
            "One kettle. Clear heat. No borrowed claims.",
            "Fictional brand · private Studio preview.",
        ],
        "characters": [{"name": "Calder Finch", "color": (72, 108, 140)}],
        "palette": ((40, 56, 64), (180, 156, 120)),
    },
    "childrens_story": {
        "brand": "Pip and the Paper Moon",
        "title": "Pip and the Paper Moon",
        "cta": "",
        "seconds": 150,
        "width": 960,
        "height": 540,
        "captions": [
            "Pip Quill: I folded a paper moon and set it on the hill.",
            "Tilda Map: I hummed a new path for the lantern-cart.",
            "Pip Quill: The crease turned, so I waved the lantern twice.",
            "Tilda Map: I counted the next harbor mark aloud.",
            "Pip Quill: We shared the map and waited for the glow.",
            "Tilda Map: We followed the silver crease until morning.",
        ],
        "characters": [
            {"name": "Pip Quill", "color": (216, 140, 88)},
            {"name": "Tilda Map", "color": (88, 140, 168)},
        ],
        "palette": ((48, 72, 120), (240, 200, 140)),
    },
    "music_video": {
        "brand": "Copper Rail Trio",
        "title": "Copper Rail Trio — Last Platform Waltz",
        "cta": "Original score · Copper Rail Trio (fictional)",
        "seconds": 180,
        "width": 960,
        "height": 540,
        "captions": [
            "Last Platform Waltz — original Copper Rail Trio.",
            "Brass on the downbeat, windows on the cut.",
            "Nico turns; Remy answers on the rim.",
            "Cue cut on the platform waltz.",
            "No licensed catalog. No borrowed hook.",
        ],
        "characters": [
            {"name": "Nico Vale", "color": (168, 84, 64)},
            {"name": "Remy Cole", "color": (64, 96, 128)},
        ],
        "palette": ((32, 32, 48), (176, 96, 64)),
    },
    "original_soundtrack": {
        "brand": "Copper Rail Trio",
        "title": "Copper Rail Trio — platform score",
        "seconds": 150,
        "genre": "cinematic",
        "mood": "bright",
    },
    "movie": {
        "brand": "The Lantern Cartographers",
        "title": "The Lantern Cartographers",
        "seconds": 1800,
        "chapter_count": 6,
        "width": 960,
        "height": 540,
        "characters": [
            {"name": "Wren Solace", "color": (200, 148, 84)},
            {"name": "Bram Kite", "color": (84, 116, 148)},
            {"name": "Nim Harbor", "color": (148, 92, 120)},
        ],
    },
    "business_production_package": {
        "brand": "Willow & Pine Provisions",
        "title": "Willow & Pine Provisions kit",
        "cta": "Willow & Pine Provisions · fictional grocer",
        "file_stem": "A07-willow-pine",
        "image_stem": "A07-willow-pine",
        "social_seconds": 30,
        "seconds_variants": (15, 30, 60),
        "captions": [
            "Willow & Pine Provisions opens at first light.",
            "Maren sets the crate, then the counter.",
            "Original grocer, original shelves, original story.",
            "Visit the aisle, then the porch light.",
            "Willow & Pine Provisions · fictional grocer.",
        ],
        "characters": [{"name": "Maren Willow", "color": (96, 132, 88)}],
        "palette": ((36, 56, 44), (120, 148, 96)),
        "palette_character": ((80, 108, 72), (220, 200, 160)),
        "palette_background": ((36, 56, 44), (120, 148, 96)),
        "palette_marketing": ((88, 64, 48), (212, 180, 120)),
        "brief": (
            "Willow & Pine Provisions is a fictional neighborhood grocer. "
            "This package holds a 30-second commercial, a vertical social cut, "
            "original stills, and this brand brief. Not a live offer."
        ),
    },
    "image_production": {
        "brand": "Willow & Pine Provisions",
        "title": "Willow & Pine stills",
        "character": {"name": "Maren Willow", "color": (96, 132, 88)},
        "palette_character": ((80, 108, 72), (220, 200, 160)),
        "palette_background": ((36, 56, 44), (120, 148, 96)),
        "palette_marketing": ((88, 64, 48), (212, 180, 120)),
    },
    "educational_cartoon": {
        "brand": "Harbor Tide Lesson",
        "title": "Harbor Tide Lesson — six friends count the buoys",
        "cta": "",
        "seconds": 90,
        "width": 960,
        "height": 540,
        "file_stem": "B01-harbor-tide-lesson",
        "captions": [
            "Mira Quill: Six buoys mark the harbor path.",
            "Theo Reed: Count with me: one, then two.",
            "Nia Lamp: Three sits by the quiet dock.",
            "Calder Finch: Four leans toward the channel.",
            "Remy Cole: Five is the last red mark.",
            "Lina Reed: Six, and the lesson is done.",
        ],
        "characters": [
            {"name": "Mira Quill", "color": (216, 140, 88), "relative_height": 0.92, "wardrobe": "amber coat"},
            {"name": "Theo Reed", "color": (72, 124, 168), "relative_height": 1.18, "wardrobe": "navy vest"},
            {"name": "Nia Lamp", "color": (188, 96, 120), "relative_height": 0.86, "wardrobe": "rose scarf"},
            {"name": "Calder Finch", "color": (96, 140, 108), "relative_height": 1.10, "wardrobe": "olive apron"},
            {"name": "Remy Cole", "color": (168, 84, 64), "relative_height": 1.00, "wardrobe": "copper jacket"},
            {"name": "Lina Reed", "color": (196, 132, 72), "relative_height": 0.96, "wardrobe": "brass lantern pin"},
        ],
        "palette": ((36, 64, 96), (212, 176, 112)),
    },
}


def _test_seconds(default: float) -> float:
    raw = str(os.getenv("NOVA_CREATIVE_DIRECTOR_ACCEPTANCE_SECONDS") or "").strip()
    if not raw:
        return float(default)
    try:
        value = float(raw)
    except ValueError:
        return float(default)
    if value <= 0:
        return float(default)
    return min(float(default), value)


def movie_preview_seconds() -> float:
    """HTTP/local movie preview cap. Never the 1800s production encode."""
    raw = str(os.getenv("NOVA_CREATIVE_DIRECTOR_MOVIE_PREVIEW_SECONDS") or "12").strip()
    try:
        value = float(raw)
    except ValueError:
        value = 12.0
    return _test_seconds(min(max(value, 2.0), 30.0))


def movie_production_seconds(session: dict[str, Any] | None = None) -> float:
    """Reviewed long-form export cap. Separate from the 30-second preview."""
    wanted = 1800.0
    if session:
        plan = session.get("plan") or {}
        if plan.get("duration_seconds"):
            wanted = float(plan["duration_seconds"])
    return min(max(wanted, 2.0), float(plan_duration_cap("movie")))


def _session_fixture(category: str, session: dict[str, Any]) -> dict[str, Any]:
    """Overlay the session plan onto the original fictional fixture palette."""
    fx = dict(FIXTURES[category])
    plan = session.get("plan") or {}
    title = str(session.get("title") or plan.get("title") or "").strip()
    if title:
        fx["title"] = title[:200]
    painted = []
    fallback = (fx.get("characters") or [{"color": (160, 120, 80)}])[0].get("color", (160, 120, 80))
    for row in plan.get("characters") or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        color = row.get("color")
        if not (isinstance(color, (list, tuple)) and len(color) == 3):
            color = fallback
        else:
            try:
                color = tuple(max(0, min(255, int(c))) for c in color)
            except (TypeError, ValueError):
                color = fallback
        identity = {"name": name[:40], "color": tuple(color)}
        try:
            height = float(row.get("relative_height") or 0)
        except (TypeError, ValueError):
            height = 0.0
        if height <= 0:
            match = next((item for item in (fx.get("characters") or []) if str(item.get("name") or "") == name[:40]), None)
            try:
                height = float((match or {}).get("relative_height") or 1.0)
            except (TypeError, ValueError):
                height = 1.0
        identity["relative_height"] = height
        wardrobe = str(row.get("wardrobe") or row.get("clothing") or "").strip()
        if not wardrobe:
            match = next((item for item in (fx.get("characters") or []) if str(item.get("name") or "") == name[:40]), None)
            wardrobe = str((match or {}).get("wardrobe") or (match or {}).get("clothing") or "").strip()
        if wardrobe:
            identity["wardrobe"] = wardrobe[:80]
        painted.append(identity)
    if painted:
        fx["cast_planned"] = len(painted)
        fx["characters"] = painted
        fx["character"] = painted[0]
        fx["cast_shown"] = min(len(painted), MOTION_VISIBLE_CAST)
    if category != "movie" and plan.get("duration_seconds"):
        fx["seconds"] = min(max(float(plan["duration_seconds"]), 1.0), float(plan_duration_cap(category)))
    prompt = str(session.get("prompt") or plan.get("prompt") or "").strip()
    if prompt and fx.get("captions"):
        captions = list(fx["captions"])
        speaker, _line = parse_spoken_caption(captions[0])
        if speaker:
            # Keep assigned speaker-to-line captions. Never replace dialogue with the prompt.
            pass
        else:
            captions[0] = prompt[:90]
            fx["captions"] = captions
    brief = session.get("customer_brief") or plan.get("customer_brief") or {}
    if isinstance(brief, dict) and brief:
        for key in (
            "brand",
            "title",
            "cta",
            "brief",
            "file_stem",
            "image_stem",
            "palette",
            "palette_character",
            "palette_background",
            "palette_marketing",
        ):
            if brief.get(key) is not None:
                fx[key] = brief[key]
        if brief.get("captions"):
            fx["captions"] = list(brief["captions"])
        if brief.get("characters"):
            fx["characters"] = list(brief["characters"])
            fx["character"] = brief["characters"][0]
        if brief.get("seconds") is not None:
            fx["seconds"] = min(max(float(brief["seconds"]), 1.0), float(plan_duration_cap(category)))
        if brief.get("seconds_variants"):
            fx["seconds_variants"] = tuple(brief["seconds_variants"])
    return fx


def _category_work(root: Path, session: dict[str, Any]) -> Path:
    epoch = int(session.get("preview_epoch") or 0)
    folder = root / str(session.get("owner_id") or "owner") / str(session.get("id") or "session") / f"acceptance-{epoch}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def render_category_preview(session: dict[str, Any], root: Path, *, longform_seconds: float | None = None) -> dict[str, Any]:
    category = str(session.get("category") or "")
    title = str(session.get("title") or (session.get("plan") or {}).get("title") or FIXTURES.get(category, {}).get("title") or "Director preview")
    assert_not_protected(project_id=session.get("studio_project_id"), title=title, extra_text=session.get("prompt"), operation="acceptance_render")
    assert_fixture_is_original(title, session.get("prompt"), json.dumps(FIXTURES.get(category) or {}))
    work = _category_work(root, session)
    if category == "social_media_video":
        return _render_social(work, session)
    if category == "business_commercial":
        return _render_commercial(work, session)
    if category == "childrens_story":
        return _render_story(work, session)
    if category == "educational_cartoon":
        return _render_educational_cartoon(work, session)
    if category == "music_video":
        return _render_music_video(work, session)
    if category == "original_soundtrack":
        return _render_soundtrack(work, session)
    if category == "movie":
        from app.core.nova.creative_studio.director_movie_bridge import (
            render_director_imported_movie,
            session_has_imported_characters,
        )

        if session_has_imported_characters(session):
            encoded = render_director_imported_movie(session, work)
            output = Path(encoded["output"])
            return {
                "ok": True,
                "message": "Director rendered the imported cast with articulated Movie Studio animation, speech-driven mouths, and verified audio.",
                "acceptance_id": "A06",
                "artifacts": [{"kind": "video", "path": str(output)}],
                "quality": encoded,
                "director_tools": encoded.get("director_tools"),
            }
        return _render_movie(work, session, longform_seconds=longform_seconds)
    if category == "business_production_package":
        return _render_package(work, session)
    if category == "image_production":
        return _render_images(work, session)
    raise ValueError(f"Unsupported category {category}")


def _artifact(kind: str, path: Path, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    row = {"kind": kind, "path": str(path), "name": path.name, **(extra or {})}
    if path.is_file():
        from app.core.nova.creative_studio.director_media import sha256_file

        row["sha256"] = sha256_file(path)
        row["size_bytes"] = path.stat().st_size
    return row


def _imported_audio_seconds(session: dict[str, Any], fallback: float) -> float:
    """Imported soundtrack/narration duration controls music and score exports.

    Never longer than the reviewed plan or the category cap. A short authorized
    track may still shorten the export.
    """
    from app.core.nova.creative_studio.director_library import imported_bundle
    from app.core.nova.creative_studio.director_media import probe_media

    bundle = imported_bundle(session)
    audio = bundle.get("soundtrack") or bundle.get("narration")
    if audio is None or not audio.is_file():
        return float(fallback)
    try:
        probed = float(probe_media(audio).get("duration_seconds") or 0.0)
    except Exception:  # noqa: BLE001 — unreadable import falls back to the plan length
        return float(fallback)
    if probed < 0.4:
        return float(fallback)
    category = str(session.get("category") or "")
    cap = float(plan_duration_cap(category)) if category else float(fallback)
    return min(probed, cap, float(fallback))


def _clip_imported_kwargs(session: dict[str, Any]) -> dict[str, Any]:
    from app.core.nova.creative_studio.director_library import imported_bundle, imported_quality_class

    bundle = imported_bundle(session)
    still = bundle.get("product") or bundle.get("presenter") or bundle.get("character") or bundle.get("background")
    score = bundle.get("soundtrack")
    voice = bundle.get("narration")
    footage = bundle.get("footage")
    category = str(session.get("category") or "")
    skip_speech = category in {"music_video", "original_soundtrack"}
    kwargs: dict[str, Any] = {"quality_class": imported_quality_class(session), "skip_speech": skip_speech}
    if still is not None:
        kwargs["imported_still"] = still
    extras = []
    for role in ("character", "presenter"):
        path = bundle.get(role)
        if path is not None and path != still:
            extras.append(path)
    if extras:
        kwargs["imported_characters"] = extras
    background = bundle.get("background")
    if background is not None and background != still:
        kwargs["imported_background"] = background
    rig = bundle.get("character_rig")
    if rig is not None:
        kwargs["character_rig"] = rig
    timing = bundle.get("word_timing")
    if timing is not None:
        from app.core.nova.creative_studio.director_library import parse_word_timing

        kwargs["word_timing"] = parse_word_timing(timing)
    if score is not None:
        kwargs["imported_audio"] = score
    elif skip_speech and voice is not None:
        kwargs["imported_audio"] = voice
    if voice is not None and kwargs.get("imported_audio") != voice:
        kwargs["imported_narration"] = voice
    if footage is not None:
        kwargs["imported_footage"] = footage
    return kwargs


def _quality_note(session: dict[str, Any], draft_message: str, imported_message: str) -> str:
    from app.core.nova.creative_studio.director_library import imported_quality_class

    if imported_quality_class(session) == "user_imported":
        return imported_message
    return draft_message


def _cues_from_encoded(encoded: dict[str, Any], fallback: list[tuple[float, float, str]]) -> list[tuple[float, float, str]]:
    rows = encoded.get("timed_cues") or []
    parsed = []
    for row in rows:
        if isinstance(row, dict):
            parsed.append((float(row.get("start") or 0), float(row.get("end") or 0), str(row.get("text") or "")))
    return parsed or fallback


def _empty_cast_generated_lines(plan: dict[str, Any], lines: list[str]) -> bool:
    """Storyboard filler invented because no cast was planned. Not authored dialogue."""
    from app.core.nova.creative_studio.director_performance import attributed_story_lines, enough_story_lines

    spoken = [str(line).strip() for line in lines if str(line).strip()]
    if plan.get("characters") or not spoken:
        return False
    title = str(plan.get("title") or plan.get("prompt") or "Harbor Tide")
    generated = set(enough_story_lines([], title=title, count=max(8, len(spoken) + 2)))
    generated.update(attributed_story_lines([], title=title))
    return all(line in generated for line in spoken)


def _use_plan_speech(plan: dict[str, Any], lines: list[str], fallback_lines: list[str]) -> bool:
    if not lines:
        return False
    if plan.get("characters") or not fallback_lines:
        return True
    return not _empty_cast_generated_lines(plan, lines)


def _plan_preview_kwargs(session: dict[str, Any], *, seconds: float, fallback_lines: list[str], characters: list[dict[str, Any]]) -> dict[str, Any]:
    from app.core.nova.creative_studio.director_performance import scene_pause_map, scene_spoken_lines

    plan = session.get("plan") or {}
    scenes = list(plan.get("scenes") or [])
    dialogue = scene_spoken_lines(scenes)
    cues = plan.get("spoken_cues") or []
    cue_lines = [str(row.get("text") or "") for row in cues if str(row.get("text") or "").strip()]
    kwargs: dict[str, Any] = {}
    if plan.get("shots"):
        kwargs["shot_plan"] = list(plan.get("shots") or [])
    pauses = scene_pause_map(scenes)
    if pauses:
        kwargs["reaction_pauses"] = pauses
    if _use_plan_speech(plan, dialogue, fallback_lines):
        kwargs["captions"] = _timed_captions(dialogue, seconds)
        kwargs["dialogue"] = dialogue
    elif _use_plan_speech(plan, cue_lines, fallback_lines):
        kwargs["captions"] = [(float(row.get("start") or 0), float(row.get("end") or 0), str(row.get("text") or "")) for row in cues]
        kwargs["dialogue"] = cue_lines or fallback_lines
    return kwargs


def _merge_talking_plan(
    session: dict[str, Any],
    *,
    seconds: float,
    fallback_lines: list[str],
    default_captions: list[tuple[float, float, str]],
    characters: list[dict[str, Any]],
) -> tuple[list[tuple[float, float, str]], list[str], dict[str, Any]]:
    extras = _clip_imported_kwargs(session)
    extras.update(_plan_preview_kwargs(session, seconds=seconds, fallback_lines=fallback_lines, characters=characters))
    captions = extras.pop("captions", default_captions)
    dialogue = extras.pop("dialogue", fallback_lines)
    return captions, dialogue, extras


def _timed_captions(captions: list[str], seconds: float) -> list[tuple[float, float, str]]:
    if not captions:
        return [(0.0, seconds, "Original illustrated scene")]
    width = seconds / len(captions)
    rows = []
    for index, text in enumerate(captions):
        start = index * width
        end = seconds if index == len(captions) - 1 else (index + 1) * width
        rows.append((start, end, text))
    return rows


def _render_social(work: Path, session: dict[str, Any]) -> dict[str, Any]:
    fx = _session_fixture("social_media_video", session)
    stem = str(fx.get("file_stem") or "A01-harbor-lamp-social")
    video = work / f"{stem}.mp4"
    srt = work / f"{stem}.srt"
    seconds = _test_seconds(fx["seconds"])
    captions = _timed_captions(fx["captions"], seconds)
    captions, dialogue, extras = _merge_talking_plan(
        session,
        seconds=seconds,
        fallback_lines=list(fx["captions"]),
        default_captions=captions,
        characters=fx["characters"],
    )
    probe = assemble_talking_clip(
        work=work / "encode",
        output=video,
        seconds=seconds,
        width=fx["width"],
        height=fx["height"],
        palette=fx["palette"],
        title=fx["title"],
        characters=fx["characters"],
        captions=captions,
        dialogue=dialogue,
        cta=fx["cta"],
        mood="bright",
        genre="instrumental",
        **extras,
    )
    write_srt(srt, _cues_from_encoded(probe, captions))
    evidence = motion_probe_frames(video, [0.2, min(0.9, seconds - 0.05), max(0.3, seconds - 0.15)], work / "frames")
    artifacts = [_artifact("video", video, probe), _artifact("caption", srt)]
    return {
        "ok": True,
        "message": _quality_note(
            session,
            "Local vertical social preview assembled with timed puppet-keyframe motion, captions, and fictional CTA. Draft placeholder. Not photoreal.",
            "Local vertical social preview composited from imported original still or footage, captions, and fictional CTA. User-imported media. Not cinematic photoreal.",
        ),
        "acceptance_id": "A01",
        "artifacts": artifacts,
        "quality": {
            "readable_captions": True,
            "cta": fx["cta"],
            "aspect": f"{fx['width']}x{fx['height']}",
            "genuine_photoreal_motion": False,
            "lip_sync": False,
            "render_mode": probe.get("render_mode") or "illustrated_puppet_keyframes",
            "quality_class": probe.get("quality_class") or "draft_placeholder",
            "motion_probe": evidence,
        },
    }


def _render_commercial(work: Path, session: dict[str, Any]) -> dict[str, Any]:
    fx = _session_fixture("business_commercial", session)
    artifacts = []
    evidence = None
    stem = str(fx.get("file_stem") or "A02-northwind-kettle")
    for planned in fx["seconds_variants"]:
        seconds = _test_seconds(planned)
        captions = _timed_captions(fx["captions"], seconds)
        video = work / f"{stem}-{planned}s.mp4"
        srt = work / f"{stem}-{planned}s.srt"
        captions, dialogue, extras = _merge_talking_plan(
            session,
            seconds=seconds,
            fallback_lines=list(fx["captions"]),
            default_captions=captions,
            characters=fx["characters"],
        )
        probe = assemble_talking_clip(
            work=work / f"encode-{planned}",
            output=video,
            seconds=seconds,
            width=fx["width"],
            height=fx["height"],
            palette=fx["palette"],
            title=fx["title"],
            characters=fx["characters"],
            captions=captions,
            dialogue=dialogue,
            cta=fx["cta"],
            mood="bright",
            genre="cinematic",
            **extras,
        )
        write_srt(srt, _cues_from_encoded(probe, captions))
        artifacts.append(_artifact("caption", srt, {"variant_seconds": planned}))
        artifacts.append(_artifact("video", video, probe))
        if planned == fx["seconds_variants"][0]:
            evidence = motion_probe_frames(video, [0.15, max(0.4, seconds / 2), max(0.5, seconds - 0.12)], work / "frames")
    longest = work / f"{stem}-captions.srt"
    write_srt(longest, _timed_captions(fx["captions"], float(fx["seconds_variants"][-1])))
    artifacts.append(_artifact("caption", longest))
    if stem == "A02-northwind-kettle":
        legacy = work / "A02-captions.srt"
        write_srt(legacy, _timed_captions(fx["captions"], float(fx["seconds_variants"][-1])))
        artifacts.append(_artifact("caption", legacy))
    return {
        "ok": True,
        "message": _quality_note(
            session,
            "Local 15/30/60 commercial variants assembled with moving puppet keyframes and shared brand cast. Draft placeholder. Not photoreal lip sync.",
            "Local 15/30/60 commercial variants composited from imported original product or presenter stills. User-imported media. Not cinematic photoreal.",
        ),
        "acceptance_id": "A02",
        "artifacts": artifacts,
        "quality": {
            "variants": list(fx["seconds_variants"]),
            "genuine_photoreal_motion": False,
            "lip_sync": False,
            "render_mode": probe.get("render_mode") or "illustrated_puppet_keyframes",
            "quality_class": probe.get("quality_class") or "draft_placeholder",
            "motion_probe": evidence,
        },
    }


def _render_educational_cartoon(work: Path, session: dict[str, Any]) -> dict[str, Any]:
    from app.core.nova.creative_studio.director_motion import attributed_dialogue

    fx = _session_fixture("educational_cartoon", session)
    stem = str(fx.get("file_stem") or "B01-harbor-tide-lesson")
    video = work / f"{stem}.mp4"
    seconds = _test_seconds(fx["seconds"])
    lines = attributed_dialogue(list(fx["captions"]), list(fx["characters"]))
    captions = _timed_captions(lines, seconds)
    captions, dialogue, extras = _merge_talking_plan(
        session,
        seconds=seconds,
        fallback_lines=lines,
        default_captions=captions,
        characters=fx["characters"],
    )
    probe = assemble_talking_clip(
        work=work / "encode",
        output=video,
        seconds=seconds,
        width=fx["width"],
        height=fx["height"],
        palette=fx["palette"],
        title=fx["title"],
        characters=fx["characters"],
        captions=captions,
        dialogue=dialogue,
        mood="warm",
        genre="instrumental",
        **extras,
    )
    write_srt(work / f"{stem}.srt", _cues_from_encoded(probe, captions))
    evidence = motion_probe_frames(video, [0.2, max(0.6, seconds / 2), max(0.8, seconds - 0.12)], work / "frames")
    sfx = work / f"{stem}-buoy.wav"
    write_score_wav(sfx, seconds=min(1.0, seconds), mood="bright", genre="instrumental")
    return {
        "ok": True,
        "message": (
            "Fictional six-character educational cartoon assembled with size-aware staging, "
            "speaker-matched captions, and local synthetic narration when espeak-ng is present. "
            "Not a 90-second finished production when shortened by the test cap. "
            "Not photoreal. Not phoneme-accurate lip sync. Not Magical Forest. Not Kids Letters. "
            "Original instrumental SFX only; not singing."
        ),
        "acceptance_id": "B01",
        "artifacts": [
            _artifact("video", video, probe),
            _artifact("caption", work / f"{stem}.srt"),
            _artifact("sfx", sfx, {"original": True, "singing": False, "voice_kind": "instrumental_only"}),
        ],
        "quality": {
            "duration_target": fx["seconds"],
            "cast_count": len(fx["characters"]),
            "speaker_matched_captions": True,
            "genuine_photoreal_motion": False,
            "lip_sync": False,
            "phoneme_accurate": False,
            "voice_kind": probe.get("voice_kind"),
            "missing_capability": probe.get("missing_capability"),
            "render_mode": probe.get("render_mode") or "illustrated_puppet_keyframes",
            "quality_class": probe.get("quality_class") or "draft_placeholder",
            "motion_probe": evidence,
            "human_av_review": "NOT_RUN",
            "owner_acceptance": "NOT_RUN",
        },
    }


def _render_story(work: Path, session: dict[str, Any]) -> dict[str, Any]:
    fx = _session_fixture("childrens_story", session)
    video = work / "A03-pip-paper-moon.mp4"
    seconds = _test_seconds(fx["seconds"])
    from app.core.nova.creative_studio.director_motion import attributed_dialogue

    lines = attributed_dialogue(list(fx["captions"] or ["Pip Quill: I folded a paper moon and set it on the hill."]), list(fx["characters"]))
    captions = _timed_captions(lines, seconds)
    captions, dialogue, extras = _merge_talking_plan(
        session,
        seconds=seconds,
        fallback_lines=lines,
        default_captions=captions,
        characters=fx["characters"],
    )
    probe = assemble_talking_clip(
        work=work / "encode",
        output=video,
        seconds=seconds,
        width=fx["width"],
        height=fx["height"],
        palette=fx["palette"],
        title=fx["title"],
        characters=fx["characters"],
        captions=captions,
        dialogue=dialogue,
        mood="warm",
        genre="instrumental",
        **extras,
    )
    write_srt(work / "A03-pip-paper-moon.srt", _cues_from_encoded(probe, captions))
    evidence = motion_probe_frames(video, [0.2, max(0.6, seconds / 2), max(0.8, seconds - 0.12)], work / "frames")
    return {
        "ok": True,
        "message": _quality_note(
            session,
            "Original children's story preview assembled with expressive puppet cast, timed dialogue captions, and original score. Approximate mouth motion from caption windows and local RMS, not phoneme-accurate lip sync. Draft placeholder. Not photoreal animation.",
            "Original children's story preview composited from imported character or background stills with approximate mouth motion from caption windows and local RMS. Not phoneme-accurate. User-imported media. Not Magical Forest. Not photoreal animation.",
        ),
        "acceptance_id": "A03",
        "artifacts": [_artifact("video", video, probe), _artifact("caption", work / "A03-pip-paper-moon.srt")],
        "quality": {
            "duration_target": fx["seconds"],
            "genuine_photoreal_motion": False,
            "lip_sync": False,
            "mouth_cues": probe.get("mouth_cues") or "timed_caption_windows_and_oscillation",
            "phoneme_accurate": False,
            "render_mode": probe.get("render_mode") or "illustrated_puppet_keyframes",
            "quality_class": probe.get("quality_class") or "draft_placeholder",
            "motion_probe": evidence,
        },
    }


def _render_music_video(work: Path, session: dict[str, Any]) -> dict[str, Any]:
    fx = _session_fixture("music_video", session)
    video = work / "A04-copper-rail-trio.mp4"
    seconds = _test_seconds(_imported_audio_seconds(session, fx["seconds"]))
    captions = _timed_captions(fx["captions"], seconds)
    probe = assemble_talking_clip(
        work=work / "encode",
        output=video,
        seconds=seconds,
        width=fx["width"],
        height=fx["height"],
        palette=fx["palette"],
        title=fx["title"],
        characters=fx["characters"],
        captions=captions,
        dialogue=list(fx["captions"]),
        cta=fx["cta"],
        mood="bright",
        genre="hiphop",
        **_clip_imported_kwargs(session),
    )
    rights = work / "A04-rights.json"
    imported = _clip_imported_kwargs(session)
    beats = probe.get("shot_count")
    rights.write_text(
        json.dumps(
            {
                "title": fx["title"],
                "original_music": not bool(imported.get("imported_audio")),
                "imported_original_audio": bool(imported.get("imported_audio")),
                "licensed_catalog": False,
                "sample_library": False,
                "paid_provider_charges": False,
                "beat_cuts": bool(probe.get("beat_cuts")),
                "shot_count": beats,
                "sync_claim": "approximate_rms_or_equal_cuts",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "ok": True,
        "message": _quality_note(
            session,
            "Original music video preview assembled with timed puppet motion against an original score. Draft placeholder. Not a licensed catalog.",
            "Music video preview muxed from an imported original authorized track with approximate RMS or equal cuts. User-imported audio. Not a licensed catalog. Not cinematic photoreal. Sync is approximate.",
        ),
        "acceptance_id": "A04",
        "artifacts": [_artifact("video", video, probe), _artifact("rights", rights)],
        "quality": {
            "genuine_photoreal_motion": False,
            "original_music": not bool(imported.get("imported_audio")),
            "imported_original_audio": bool(imported.get("imported_audio")),
            "render_mode": probe.get("render_mode") or "illustrated_puppet_keyframes",
            "quality_class": probe.get("quality_class") or "draft_placeholder",
            "motion_probe": motion_probe_frames(video, [0.2, max(0.6, seconds / 2), max(0.8, seconds - 0.12)], work / "frames"),
        },
    }


def _render_soundtrack(work: Path, session: dict[str, Any]) -> dict[str, Any]:
    fx = _session_fixture("original_soundtrack", session)
    audio = work / "A05-copper-rail-platform.wav"
    imported = _clip_imported_kwargs(session)
    seconds = _test_seconds(_imported_audio_seconds(session, fx["seconds"]))
    if imported.get("imported_audio"):
        from app.core.nova.creative_studio.director_media import fit_wav_duration

        info = {
            "ok": True,
            "output_wav": str(audio),
            "duration_seconds": seconds,
            "original_music_generated": False,
            "imported_original_audio": True,
            "sample_library_used": False,
            "paid_provider_charges": False,
        }
        fit_wav_duration(imported["imported_audio"], audio, seconds=seconds)
    else:
        info = write_score_wav(audio, seconds=seconds, mood=fx["mood"], genre=fx["genre"])
    faded = work / "A05-copper-rail-platform-faded.wav"
    mp3 = work / "A05-copper-rail-platform.mp3"
    fade_out_start = max(0.2, float(seconds) - 0.55)
    fade_cmd = [
        _ffmpeg(),
        "-y",
        "-i",
        str(audio),
        "-af",
        f"afade=t=in:st=0:d=0.35,afade=t=out:st={fade_out_start:.3f}:d=0.5",
        "-ar",
        "48000",
        str(faded),
    ]
    fade_run = subprocess.run(fade_cmd, check=False, capture_output=True, text=True, timeout=60)
    if fade_run.returncode == 0 and faded.is_file() and faded.stat().st_size > 200:
        faded.replace(audio)
        info["fade"] = True
    mp3_cmd = [
        _ffmpeg(),
        "-y",
        "-i",
        str(audio),
        "-codec:a",
        "libmp3lame",
        "-q:a",
        "4",
        str(mp3),
    ]
    mp3_run = subprocess.run(mp3_cmd, check=False, capture_output=True, text=True, timeout=60)
    mp3_ok = mp3_run.returncode == 0 and mp3.is_file() and mp3.stat().st_size > 200
    info["output_mp3"] = str(mp3) if mp3_ok else ""
    peak = wav_peak_ratio(audio)
    rights = work / "A05-rights.json"
    rights.write_text(
        json.dumps(
            {
                "title": fx["title"],
                "original_music_generated": not bool(imported.get("imported_audio")),
                "imported_original_audio": bool(imported.get("imported_audio")),
                "sample_library_used": False,
                "paid_provider_charges": False,
                "peak_ratio": peak,
                "wav": True,
                "mp3": mp3_ok,
                "composition_quality_generation": False,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    probe = probe_media(audio)
    clipped = peak >= 0.99
    artifacts = [_artifact("audio", audio, {**probe, **info, "peak_ratio": peak}), _artifact("rights", rights)]
    if mp3_ok:
        artifacts.append(_artifact("audio", mp3, {"codec": "mp3", "container": "mp3"}))
    return {
        "ok": not clipped,
        "message": _quality_note(
            session,
            "Original soundtrack WAV written and assigned to this isolated project. Local synthetic score. Not a licensed catalog.",
            "Imported original authorized audio exported as WAV"
            + (" and MP3" if mp3_ok else "")
            + " for this isolated project. User-imported track. Composition-quality generation is unavailable at $0 incremental.",
        ),
        "acceptance_id": "A05",
        "artifacts": artifacts,
        "quality": {
            "clipping": clipped,
            "duration_target": fx["seconds"],
            "quality_class": "user_imported" if imported.get("imported_audio") else "locally_rendered",
        },
    }


def _render_movie(work: Path, session: dict[str, Any], *, longform_seconds: float | None) -> dict[str, Any]:
    fx = _session_fixture("movie", session)
    seconds = float(longform_seconds if longform_seconds is not None else movie_preview_seconds())
    imported = _clip_imported_kwargs(session)
    result = render_or_resume_longform(
        work / "movie",
        title=fx["title"],
        total_seconds=seconds,
        chapter_count=fx["chapter_count"],
        width=fx["width"],
        height=fx["height"],
        characters=fx["characters"],
        resume=True,
        imported_still=imported.get("imported_still"),
        imported_audio=imported.get("imported_audio"),
        imported_footage=imported.get("imported_footage"),
        imported_narration=imported.get("imported_narration"),
        imported_background=imported.get("imported_background"),
        imported_characters=imported.get("imported_characters"),
        character_rig=imported.get("character_rig"),
        quality_class=imported.get("quality_class") or "draft_placeholder",
    )
    output = Path(result["output"]["path"])
    return {
        "ok": True,
        "message": (
            f"Segmented long-form join wrote {result['output']['duration_seconds']} seconds. "
            + (
                "Chapters composited from imported original stills or footage. User-imported media. Not a 30-minute customer-quality cinematic export."
                if imported.get("imported_still") or imported.get("imported_footage")
                else "Illustrated puppet-keyframe chapters with original scores, not photoreal cinematic animation. Full customer-quality 30-minute export remains pending."
            )
        ),
        "acceptance_id": "A06",
        "planned_seconds": fx["seconds"],
        "rendered_seconds": result["output"]["duration_seconds"],
        "full_length": abs(float(result["output"]["duration_seconds"]) - 1800) <= 2.0,
        "artifacts": [_artifact("video", output, result["output"]), _artifact("manifest", work / "movie" / "longform-manifest.json")],
        "quality": {
            "genuine_photoreal_motion": False,
            "lip_sync": False,
            "render_mode": (
                "imported_footage_composite"
                if imported.get("imported_footage")
                else "segmented_puppet_keyframe_chapters"
            ),
            "quality_class": imported.get("quality_class") or "draft_placeholder",
            "full_length_customer_quality": False,
            "resume": result.get("resumed"),
        },
    }


def _render_images(work: Path, session: dict[str, Any]) -> dict[str, Any]:
    fx = _session_fixture("image_production", session)
    stem = str(fx.get("image_stem") or fx.get("file_stem") or "A08")
    if stem == "A08":
        character = work / "A08-character.png"
        background = work / "A08-background.png"
        marketing = work / "A08-marketing.jpg"
        marketing_png = work / "A08-marketing-source.png"
        rights = work / "A08-rights.json"
    else:
        character = work / f"{stem}-character.png"
        background = work / f"{stem}-background.png"
        marketing = work / f"{stem}-marketing.jpg"
        marketing_png = work / f"{stem}-marketing-source.png"
        rights = work / f"{stem}-rights.json"
    brand = str(fx.get("brand") or "Willow & Pine Provisions")
    imported = _clip_imported_kwargs(session)
    source_still = imported.get("imported_still")
    work.mkdir(parents=True, exist_ok=True)
    if source_still is not None:
        from app.core.nova.creative_studio.director_library import compose_imported_poster

        compose_imported_poster(
            character,
            width=1024,
            height=1024,
            title=str(fx.get("character", {}).get("name") or brand),
            caption="Original character artwork",
            product=source_still,
        )
        compose_imported_poster(
            background,
            width=1920,
            height=1080,
            title=f"{brand} storefront",
            caption="Original background",
            product=source_still,
        )
        compose_imported_poster(
            marketing_png,
            width=1080,
            height=1350,
            title=brand,
            caption="Fictional marketing still",
            product=source_still,
        )
    else:
        draw_original_scene(
            character,
            width=1024,
            height=1024,
            palette=fx["palette_character"],
            title=fx["character"]["name"],
            subtitle="Original character artwork",
            characters=[fx["character"]],
            badge="PNG · 1:1",
        )
        draw_original_scene(
            background,
            width=1920,
            height=1080,
            palette=fx["palette_background"],
            title=f"{brand} storefront",
            subtitle="Original background",
            badge="PNG · 16:9",
        )
        draw_original_scene(
            marketing_png,
            width=1080,
            height=1350,
            palette=fx["palette_marketing"],
            title=brand,
            subtitle="Fictional marketing still",
            characters=[fx["character"]],
            badge="JPEG · 4:5",
        )
    burn_caption(marketing_png, marketing, brand, cta=str(fx.get("cta") or "Fictional brand · not a live offer"))
    rights.write_text(
        json.dumps({"original_artwork": True, "likeness": False, "paid_provider_charges": False}, indent=2),
        encoding="utf-8",
    )
    return {
        "ok": True,
        "message": "Original character, background, and marketing images exported.",
        "acceptance_id": "A08",
        "artifacts": [
            _artifact("image", character, {"aspect": "1:1"}),
            _artifact("image", background, {"aspect": "16:9"}),
            _artifact("image", marketing, {"aspect": "4:5"}),
            _artifact("rights", rights),
        ],
        "quality": {
            "original_illustrated": True,
            "ai_image_provider": False,
            "quality_class": "user_imported" if source_still is not None else "draft_placeholder",
        },
    }


def _package_customer_brief(fx: dict[str, Any]) -> dict[str, Any]:
    """One fictional customer identity for every nested package member."""
    return {
        "brand": fx["brand"],
        "title": fx["title"],
        "cta": fx["cta"],
        "captions": list(fx.get("captions") or []),
        "characters": list(fx.get("characters") or [{"name": "Maren Willow", "color": (96, 132, 88)}]),
        "file_stem": fx.get("file_stem") or "A07-willow-pine",
        "image_stem": fx.get("image_stem") or "A07-willow-pine",
        "seconds": fx.get("social_seconds") or 30,
        "seconds_variants": tuple(fx.get("seconds_variants") or (15, 30, 60)),
        "palette": fx.get("palette"),
        "palette_character": fx.get("palette_character"),
        "palette_background": fx.get("palette_background"),
        "palette_marketing": fx.get("palette_marketing"),
        "brief": fx.get("brief"),
    }


def _render_package(work: Path, session: dict[str, Any]) -> dict[str, Any]:
    fx = _session_fixture("business_production_package", session)
    brief_payload = _package_customer_brief(fx)
    nested = {
        **session,
        "id": session["id"] + "-pkg",
        "category": "business_commercial",
        "title": fx["brand"] + " commercial",
        "prompt": fx["brief"],
        "customer_brief": {**brief_payload, "title": f"{fx['brand']} — storefront commercial"},
    }
    commercial = _render_commercial(work / "commercial", nested)
    social_session = {
        **session,
        "id": session["id"] + "-pkg-social",
        "category": "social_media_video",
        "title": fx["brand"] + " social",
        "prompt": fx["brief"],
        "customer_brief": {
            **brief_payload,
            "title": f"{fx['brand']} — vertical social",
            "file_stem": f"{brief_payload['file_stem']}-social",
        },
    }
    social = _render_social(work / "social", social_session)
    images = _render_images(
        work / "images",
        {
            **session,
            "id": session["id"] + "-pkg-images",
            "category": "image_production",
            "title": fx["title"],
            "prompt": fx["brief"],
            "customer_brief": brief_payload,
        },
    )
    brief = work / "brand-brief.txt"
    brief.write_text(fx["brief"], encoding="utf-8")
    manifest = work / "package-manifest.json"
    files = {
        "brand-brief.txt": brief,
    }
    for row in commercial["artifacts"] + social["artifacts"] + images["artifacts"]:
        path = Path(row["path"])
        files[f"{row['kind']}/{path.name}"] = path
    manifest.write_text(
        json.dumps(
            {
                "brand": fx["brand"],
                "members": sorted(files),
                "fictional": True,
                "publishing": False,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    files["package-manifest.json"] = manifest
    archive = work / "A07-willow-pine-package.zip"
    zipped = write_zip(archive, files, replace=True)
    return {
        "ok": True,
        "message": "Private business production package ZIP written. Individual members stay openable.",
        "acceptance_id": "A07",
        "artifacts": [_artifact("zip", archive, zipped), _artifact("manifest", manifest)],
        "quality": {"members": zipped["members"], "fictional_brand": fx["brand"]},
    }


def run_acceptance_suite(root: Path, owner_id: str, *, longform_seconds: float = 12.0) -> dict[str, Any]:
    """Create isolated synthetic sessions and render every registered fixture category."""
    from app.core.nova.creative_studio.director import CreativeDirector

    director = CreativeDirector()
    results = {}
    for category, fx in FIXTURES.items():
        presented = director.create_session(
            owner_id,
            prompt=f"Create {fx.get('title') or category} as an original isolated fixture.",
            category=category,
            mode="guided",
        )
        session_id = presented["id"]
        director.apply_action(owner_id, session_id, "update_plan", {"category": category, "title": fx.get("title") or category})
        director.apply_action(owner_id, session_id, "create_project", {"title": fx.get("title") or category})
        director.apply_action(owner_id, session_id, "generate_script", {})
        director.apply_action(owner_id, session_id, "generate_storyboard", {})
        director.apply_action(owner_id, session_id, "acknowledge_rights", {"original_or_cleared": True, "consent_acknowledged": True})
        director.apply_action(owner_id, session_id, "validate_missing", {})
        raw = director.store.get(owner_id, session_id)
        assert raw is not None
        if category == "movie":
            rendered = render_category_preview(raw, root, longform_seconds=longform_seconds)
        else:
            rendered = render_category_preview(raw, root)
        raw.setdefault("artifacts", []).extend(rendered.get("artifacts") or [])
        director.store.save(raw)
        results[category] = {"session_id": session_id, **rendered}
    return {"ok": True, "owner_id": owner_id, "categories": results}
