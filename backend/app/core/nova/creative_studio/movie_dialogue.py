"""Explicit line-specific, owner-only dialogue validation bindings.

Legacy scene voices remain supported. Line clips never replace a character's
default voice or another line's clip. Off-screen dialogue is opt-in and never
creates a Character Library entry or substitute artwork.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.movie_studio import MovieStudioError, names_match
from app.core.nova.creative_studio.movie_encode import FPS
from app.core.nova.creative_studio.movie_render import MovieRenderError, _segments_for_scene

MAX_DIALOGUE_VALIDATION_SECONDS = 90.0
MAX_DIALOGUE_VALIDATION_LINES = 24
MAX_LONG_FORM_SECONDS = 1800.0
MAX_LONG_FORM_LINES = 500


def check_line_order(rows: list[dict[str, Any]]) -> None:
    """Lines play in storyboard order, so a line placed in an earlier scene would play out of turn."""
    latest = 0
    for number, row in enumerate(rows, 1):
        scene = int(row.get("scene") or 0)
        if 0 < scene < latest:
            raise MovieStudioError(
                "DIALOGUE_ORDER",
                f"Line {number} is in scene {scene}, but an earlier line is in scene {latest}. "
                "Give each script line a scene number, in storyboard order, and import the script again before recording lines.",
            )
        latest = max(latest, scene)


def line_binding(package: dict[str, Any], number: int, name: str,
                 seconds: float, offscreen: bool) -> dict[str, Any]:
    rows = package.get("dialogue") or []
    if not 1 <= number <= len(rows):
        raise MovieStudioError("INVALID_INPUT", "Choose an existing dialogue line number.")
    check_line_order(rows)
    row = rows[number - 1]
    if not math.isfinite(seconds) or not 0.1 <= seconds <= 24:
        raise MovieStudioError("INVALID_INPUT", "Enter a line duration between 0.1 and 24 seconds.")
    character_id = str(row.get("character_id") or "")
    character = next((c for c in package.get("characters") or []
                      if character_id and str(c.get("id") or "") == character_id), None)
    if offscreen:
        if character_id:
            raise MovieStudioError("INVALID_INPUT", "Off-screen dialogue is only for an explicitly unassigned speaker.")
        if not names_match(name, row.get("character") or ""):
            raise MovieStudioError("DIALOGUE_VOICE_MISMATCH", "Recording name must match the selected line's script speaker.")
    elif not character:
        raise MovieStudioError("CHARACTER_REQUIRED", "Assign this line to its matching Character Library entry or explicitly authorize off-screen dialogue.")
    elif not names_match(name, character.get("name") or ""):
        # The script may use another name, so the assigned library character decides.
        raise MovieStudioError("DIALOGUE_VOICE_MISMATCH", f"This line is assigned to {character.get('name')}. Enter that name for its recording.")
    if not int(row.get("scene") or 0) or not str(row.get("line") or "").strip():
        raise MovieStudioError("INVALID_INPUT", "The selected line must belong to an imported scene.")
    return {"number": number, "character": str(row.get("character") or ""),
            "line": str(row.get("line") or ""), "scene": int(row.get("scene") or 0),
            "character_id": character_id, "duration_seconds": seconds, "offscreen": bool(offscreen)}


def binding_matches(row: dict[str, Any], binding: dict[str, Any], number: int) -> bool:
    return (binding.get("number") == number and binding.get("line") == row.get("line")
            and binding.get("character") == row.get("character")
            and binding.get("scene") == row.get("scene")
            and str(binding.get("character_id") or "") == str(row.get("character_id") or ""))


def _frames(seconds: float) -> int:
    return max(1, math.ceil(seconds * FPS - 1e-9))


def _segments_that_fit(segments: list[list[str]], frames: int, shown: set[str]) -> list[list[str]]:
    """A short line cannot show every group, so prefer groups its scene has not shown yet."""
    if len(segments) > frames:
        segments = sorted(segments, key=lambda group: -len(set(group) - shown))[:frames]
    for group in segments:
        shown.update(group)
    return segments


def prepare_dialogue_validation(package: dict[str, Any], plan: dict[str, Any],
                                resolve_path, *, long_form: bool = False) -> dict[str, Any]:
    """Expand only the validation render, never overwrite the saved storyboard."""
    rows = package.get("dialogue") or []
    voices = {str(v.get("id") or ""): v for v in package.get("voices") or []}
    if not any(v.get("line_binding") for v in voices.values()):
        return plan  # preserve legacy behavior
    line_limit = MAX_LONG_FORM_LINES if long_form else MAX_DIALOGUE_VALIDATION_LINES
    if not rows or len(rows) > line_limit:
        raise MovieRenderError("DIALOGUE_LIMIT", f"Line validation supports at most {line_limit} dialogue lines.")
    try:
        check_line_order(rows)
    except MovieStudioError as exc:
        raise MovieRenderError(exc.code, exc.message) from exc
    by_scene = {}
    line_ids = set()
    for number, row in enumerate(rows, 1):
        candidates = [v for v in voices.values() if isinstance(v.get("line_binding"), dict)
                      and binding_matches(row, v["line_binding"], number)]
        if len(candidates) != 1:
            raise MovieRenderError("DIALOGUE_AUDIO_REQUIRED", f"Import one matching recording for dialogue line {number}.")
        voice = candidates[0]
        binding = voice["line_binding"]
        path = resolve_path(str(voice.get("url") or ""))
        if not path or not path.is_file():
            raise MovieRenderError("DIALOGUE_AUDIO_REQUIRED", f"Recording for dialogue line {number} is missing.")
        if voice["id"] in line_ids:
            raise MovieRenderError("DIALOGUE_VOICE_MISMATCH", "Each line needs its own recording.")
        line_ids.add(voice["id"])
        by_scene.setdefault(binding["scene"], []).append((number, row, voice, binding, path))
    shots = []
    used = set()
    for scene in plan.get("scenes") or []:
        source = int(scene.get("index") or 0)
        lines = by_scene.get(source, [])
        if not lines:
            # Storyboard dialogue may use the scene's own voice. The encoder still checks its speaker.
            if (scene.get("dialogue") or scene.get("dialogue_speaker_ids")) and not Path(str(scene.get("dialogue_path") or "")).is_file():
                raise MovieRenderError("DIALOGUE_AUDIO_REQUIRED", f"Scene {source} has storyboard dialogue but no recording. Add its line to the script and record it, or assign a voice to the scene.")
            shots.append({**scene, "index": len(shots)+1})
            continue
        shown: set[str] = set()
        for offset, (number, row, voice, binding, path) in enumerate(lines):
            speaker_id = str(binding.get("character_id") or "")
            offscreen = binding.get("offscreen") is True
            cast_ids = [str(c.get("id") or "") for c in scene.get("cast") or []]
            if offscreen:
                if speaker_id:
                    raise MovieRenderError("DIALOGUE_VOICE_MISMATCH", "Off-screen audio cannot animate another character.")
            elif not speaker_id or speaker_id not in cast_ids:
                raise MovieRenderError("DIALOGUE_SPEAKER_REQUIRED", f"Assign the speaker of dialogue line {number} to scene {source}.")
            seconds = float(binding.get("duration_seconds") or 0)
            if not math.isfinite(seconds) or not 0.1 <= seconds <= 24:
                raise MovieRenderError("DURATION_INVALID", f"Dialogue line {number} has an invalid duration.")
            safe_count = int((scene.get("resource_budget") or {}).get("safe_character_count") or len(cast_ids) or 1)
            shots.append({**scene, "index": len(shots)+1, "source_scene": source,
                          "line_number": number, "dialogue": row["line"],
                          "speaker_id": speaker_id, "dialogue_speaker_ids": [speaker_id] if speaker_id else [],
                          "voice_id": voice["id"], "voice_speaker_matches": True,
                          "dialogue_path": str(path), "duration_seconds": seconds,
                          "offscreen_dialogue": offscreen,
                          "transition": scene.get("transition") if not offset else "cut",
                          "segments": _segments_that_fit(
                              _segments_for_scene(cast_ids, safe_count, speaker_id, not offscreen), _frames(seconds), shown)})
            used.add(number)
        if set(cast_ids) - shown:
            raise MovieRenderError("SEGMENT_DURATION_REQUIRED", f"Scene {source}'s lines are too short to show its whole cast. Lengthen a line or reduce the cast.")
    if used != set(range(1, len(rows)+1)):
        raise MovieRenderError("DIALOGUE_SPEAKER_REQUIRED", "Every dialogue line must belong to a saved scene.")
    if [s["line_number"] for s in shots if s.get("line_number")] != list(range(1, len(rows)+1)):
        raise MovieRenderError("DIALOGUE_ORDER", "Dialogue lines must follow storyboard order.")
    # Count whole frames, as the encoder does, so a movie that cannot fit is refused before rendering.
    total = sum(_frames(float(s.get("duration_seconds") or 4)) for s in shots) / FPS
    limit = MAX_LONG_FORM_SECONDS if long_form else MAX_DIALOGUE_VALIDATION_SECONDS
    if total > limit:
        raise MovieRenderError("DIALOGUE_LIMIT", f"Full owner validation is limited to {limit:g} seconds. This movie needs {total:.2f}.")
    return {**plan, "scenes": shots, "full_dialogue_validation": True}

